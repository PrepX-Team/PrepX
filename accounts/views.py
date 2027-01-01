from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import check_password
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    PasswordResetView,
    PasswordResetDoneView,
    PasswordResetConfirmView,
    PasswordResetCompleteView,
)
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.urls import reverse_lazy
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from core.constants import QUESTIONS_PER_TEST
from feedback.models import Feedback
from teachers.models import ConductedExam

from .forms import StudentRegisterForm, TeacherRegisterForm, ProfileEditForm
from .decorators import role_required
from .models import User
from subjects.models import Subject, Topic
from questions.models import Question
from exams.models import ExamAttempt
from recommendations.services import get_recommendations
from notifications.services import Notification, notify


# ---------- Registration ----------

def _save_account(form):
    # The database is authoritative if another request registered the same
    # address or username between form validation and insertion.
    if not form.is_valid():
        return False
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        if User.objects.filter(email__iexact=form.cleaned_data['email']).exclude(pk=form.instance.pk).exists():
            form.add_error('email', 'An account with this email already exists.')
        elif User.objects.filter(username=form.instance.username).exclude(pk=form.instance.pk).exists():
            form.add_error('username', 'This username is already taken.')
        else:
            raise
        return False
    return True


def register_student(request):
    form = StudentRegisterForm(request.POST or None)

    if request.method == 'POST' and _save_account(form):
        messages.success(
            request,
            "Account created successfully. Please log in."
        )
        return redirect('login')

    return render(
        request,
        'accounts/student_register.html',
        {'form': form}
    )


def register_teacher(request):
    form = TeacherRegisterForm(request.POST or None)

    if request.method == 'POST' and _save_account(form):
        messages.success(
            request,
            "Registration successful. Your account is awaiting administrator approval."
        )
        return redirect('login')

    return render(
        request,
        'accounts/teacher_register.html',
        {'form': form}
    )


# ---------- Login / Logout ----------

def login_view(request):
    if request.user.is_authenticated:
        return redirect('role_redirect')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        # A declined applicant cannot sign in to open the notification drawer.
        # Verify their password before displaying the decision, without starting a session.
        rejection = Notification.objects.filter(
            recipient__username=username, recipient__role='teacher',
            recipient__is_approved=False, recipient__is_active=False,
            kind=Notification.Kind.REJECTED,
        ).select_related('recipient').first()
        if rejection:
            if check_password(password, rejection.recipient.password):
                messages.error(request, rejection.message)
            else:
                messages.error(request, "Invalid username or password.")
            return render(request, 'accounts/login.html')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is None:
            messages.error(request, "Invalid username or password.")

        elif not user.is_active:
            messages.error(
                request,
                "This account has been deactivated."
            )

        elif user.role == 'teacher' and not user.is_approved:
            messages.warning(
                request,
                "Your teacher account is awaiting administrator approval."
            )

        else:
            login(request, user)
            return redirect('role_redirect')

    return render(request, 'accounts/login.html')


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect('login')


@login_required
def role_redirect(request):
    """Single entry point that sends each role to its own dashboard."""

    role_map = {
        'admin': 'admin_dashboard',
        'teacher': 'teacher_dashboard',
        'student': 'student_dashboard',
    }

    return redirect(
        role_map.get(request.user.role, 'login')
    )


# ---------- Dashboards ----------

def _student_certificate_count(student):
    from certificates.models import Certificate
    from certificates.services import sync_student_certificates
    sync_student_certificates(student)
    return Certificate.objects.filter(student=student, is_revoked=False).count()


@role_required('student')
def student_dashboard(request):
    submitted_attempts = ExamAttempt.objects.filter(
        exam__isnull=True,
        student=request.user,
        status='submitted',
    )

    tests_attempted = submitted_attempts.count()

    average_score = submitted_attempts.filter(
        score__isnull=False
    ).aggregate(
        average=Avg('score')
    )['average'] or 0

    topics_started = ExamAttempt.objects.filter(
        exam__isnull=True,
        student=request.user,
        topic__isnull=False,
    ).values(
        'topic'
    ).distinct().count()

    context = {
        'recommendations': get_recommendations(request.user, limit=2),
        'tests_attempted': tests_attempted,
        'score_total': QUESTIONS_PER_TEST,
        'average_score': round(average_score, 2),
        'topics_started': topics_started,

        'certificates_earned': _student_certificate_count(request.user),
    }

    return render(
        request,
        'dashboards/student.html',
        context
    )


def _workspace(user, exams):
    reports = Feedback.visible_to(user).filter(status=Feedback.Status.OPEN)
    return {
        'exam_counts': exams.aggregate(**{
            key: Count('pk', filter=Q(status=key))
            for key, _ in ConductedExam.STATUS_CHOICES
        }),
        'open_feedback': reports.count(),
        'recent_feedback': reports[:3],
    }


@role_required('teacher')
def teacher_dashboard(request):
    exams = request.user.conducted_exams.filter(is_active=True)
    questions = Question.available_to_teacher(request.user)
    context = _workspace(request.user, exams)
    context.update({
        'my_questions': questions.filter(created_by=request.user).count(),
        'global_questions': questions.filter(is_global=True).count(),
        'recent_reports': exams.filter(status='completed').annotate(
            submissions=Count('participants', filter=Q(participants__status__in=['submitted', 'auto_submitted'])),
            enrolled=Count('participants'),
        ).order_by('-updated_at', '-pk')[:3],
    })
    return render(request, 'dashboards/teacher.html', context)


@role_required('admin')
def admin_dashboard(request):
    pending = User.objects.filter(role='teacher', is_active=True, is_approved=False)
    questions = Question.objects.filter(is_active=True, subject__is_active=True, topic__is_active=True)
    context = _workspace(request.user, ConductedExam.objects.filter(is_active=True))
    context.update({
        'total_students': User.objects.filter(role='student', is_active=True).count(),
        'total_teachers': User.objects.filter(role='teacher', is_active=True, is_approved=True).count(),
        'pending_teachers': pending.count(),
        'applications': pending.order_by('date_joined', 'pk')[:3],
        'total_subjects': Subject.objects.filter(is_active=True).count(),
        'total_topics': Topic.objects.filter(is_active=True, subject__is_active=True).count(),
        'total_questions': questions.count(),
        'global_questions': questions.filter(is_global=True, status='approved').count(),
    })
    return render(request, 'dashboards/admin.html', context)


@role_required('admin')
def pending_teachers(request):
    teachers = User.objects.filter(
        role='teacher',
        is_approved=False,
        is_active=True
    )

    return render(
        request,
        'accounts/pending_teachers.html',
        {'teachers': teachers}
    )


@role_required('admin')
@require_POST
@transaction.atomic
def approve_teacher(request, pk):
    teacher = get_object_or_404(
        User.objects.select_for_update(),
        pk=pk,
        role='teacher',
        is_active=True, is_approved=False,
    )

    teacher.is_approved = True
    teacher.save(update_fields=['is_approved'])
    notify(teacher, Notification.Kind.APPROVED, 'Your teacher account is approved.', 'teacher_dashboard')

    messages.success(
        request,
        f"{teacher.username} has been approved."
    )

    return redirect('pending_teachers')


@role_required('admin')
@require_POST
@transaction.atomic
def reject_teacher(request, pk):
    teacher = get_object_or_404(
        User.objects.select_for_update(),
        pk=pk,
        role='teacher',
        is_active=True, is_approved=False,
    )

    teacher.is_active = False
    teacher.save(update_fields=['is_active'])
    notify(teacher, Notification.Kind.REJECTED, 'Your teacher application was declined.')

    messages.info(
        request,
        f"{teacher.username}'s registration was rejected."
    )

    return redirect('pending_teachers')


# ---------- Profile ----------

@login_required
def profile_view(request):
    return render(
        request,
        'accounts/profile.html',
        {'profile_user': request.user}
    )


@login_required
def edit_profile(request):
    form = ProfileEditForm(
        request.POST or None,
        instance=request.user # pre-fills the HTML form on the screen with the user's current data andupdate this specific existing record
    )

    if request.method == 'POST' and _save_account(form):

        messages.success(
            request,
            "Profile updated successfully."
        )

        return redirect('profile')

    return render(
        request,
        'accounts/edit_profile.html',
        {'form': form}
    )


# ---------- Custom error handlers ----------

def custom_403(request, exception=None):
    return render(
        request,
        '403.html',
        status=403
    )


def custom_404(request, exception=None):
    return render(
        request,
        '404.html',
        status=404
    )


def custom_500(request):
    return render(
        request,
        '500.html',
        status=500
    )