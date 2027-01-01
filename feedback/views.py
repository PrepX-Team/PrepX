from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.decorators import role_required
from core.validation import integer
from notifications.services import Notification, notify
from .forms import FeedbackForm, ReviewForm
from .models import Feedback


@role_required('student')
@require_http_methods(['GET', 'POST'])
def submit(request):
    initial = {}
    if request.method == 'GET':
        try:
            initial = {key: integer(request.GET[key]) for key in ('question', 'exam', 'result')
                       if key in request.GET}
        except ValueError as exc:
            raise Http404 from exc
        initial['category'] = 'question' if 'question' in initial else (
            'exam' if 'exam' in initial or 'result' in initial else 'general'
        )
    form = FeedbackForm(request.POST if request.method == 'POST' else None,
                        student=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        report = form.save()
        messages.success(request, 'Feedback submitted. You can follow its progress here.')
        return redirect('feedback_detail', pk=report.pk)
    return render(request, 'feedback/submit.html', {'form': form})


@role_required('student', 'teacher', 'admin')
def feedback_list(request):
    reports = Feedback.visible_to(request.user).select_related('student', 'exam')
    status = request.GET.get('status', '')
    category = request.GET.get('category', '')
    search = request.GET.get('search', '').strip()
    if status:
        reports = reports.filter(status=status)
    if category:
        reports = reports.filter(category=category)
    if search:
        reports = reports.filter(Q(message__icontains=search) | Q(question_text__icontains=search)
                                 | Q(exam__exam_name__icontains=search))
    return render(request, 'feedback/list.html', {
        'page_obj': Paginator(reports, 15).get_page(request.GET.get('page')),
        'statuses': Feedback.Status.choices, 'categories': Feedback.Category.choices,
        'status': status, 'category': category, 'search': search,
    })


@role_required('student', 'teacher', 'admin')
@require_http_methods(['GET', 'POST'])
def detail(request, pk):
    reviewing = request.user.role in ('teacher', 'admin')
    if request.method == 'POST' and not reviewing:
        raise Http404
    with transaction.atomic():
        reports = Feedback.visible_to(request.user)
        if request.method == 'POST':
            # A teacher's visibility filter joins a nullable exam. Lock only the report.
            reports = reports.select_for_update(of=('self',))
        report = get_object_or_404(reports, pk=pk)
        form = ReviewForm(request.POST if request.method == 'POST' else None,
                          initial={'status': report.status}) if reviewing else None
        if request.method == 'POST' and form.is_valid():
            update = form.save(commit=False)
            update.feedback = report
            update.reviewer = request.user
            if update.status == report.status and not update.response:
                form.add_error('response', 'Add a response or change the status.')
            else:
                update.save()
                previous = report.status
                report.status = update.status
                report.save(update_fields=['status', 'updated_at'])
                if previous != report.status and report.status in ('resolved', 'dismissed'):
                    notify(report.student, Notification.Kind.FEEDBACK,
                           f'Feedback #{report.pk} was marked {report.get_status_display().lower()}.',
                           'feedback_detail', report.pk)
                return redirect('feedback_detail', pk=pk)
    return render(request, 'feedback/detail.html', {
        'report': report, 'form': form, 'updates': report.updates.select_related('reviewer'),
    })
