from django.contrib import messages
from django.shortcuts import render, redirect
from math import ceil

from django.db import transaction
from django.urls import reverse
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone

from accounts.decorators import role_required
from results.services import (
    ExamStateError, FINAL_STATUSES, finalize_conducted_exam, save_conducted_answer,
)
from teachers.locking import locked_exam

from teachers.models import (
    ConductedExam,
    ConductedExamParticipant,
    ConductedExamQuestion,
)


@role_required('student')
def join_exam(request):

    if request.method == 'POST':

        exam_key = request.POST.get(
            'exam_key',
            ''
        ).strip().upper()

        if not exam_key:
            messages.error(
                request,
                'Please enter an exam key.'
            )

            return render(
                request,
                'students/join_exam.html'
            )

        with transaction.atomic():
            try:
                exam = locked_exam(exam_key=exam_key, is_active=True)
            except ConductedExam.DoesNotExist:
                exam = None
            if exam and exam.status == 'waiting':
                ConductedExamParticipant.objects.get_or_create(exam=exam, student=request.user)
                return redirect('student_exam_waiting', exam_id=exam.pk)
            if (exam and exam.status == 'ongoing' and
                    exam.participants.filter(student=request.user, status='ongoing').exists()):
                # take_exam enforces the original deadline, including an expired return.
                return redirect('student_take_exam', exam_id=exam.pk)
            messages.error(request, 'Invalid key or this exam is not available to you.')

    active_exams = ConductedExam.objects.filter(
        is_active=True, status='ongoing', ends_at__gt=timezone.now(),
        participants__student=request.user, participants__status='ongoing',
    ).order_by('ends_at')
    return render(request, 'students/join_exam.html', {'active_exams': active_exams})


@role_required('student')
def exam_waiting(request, exam_id):

    participant = ConductedExamParticipant.objects.filter(
        exam_id=exam_id,
        student=request.user,
    ).select_related('exam').first()

    if participant is None:

        messages.error(
            request,
            'You have not joined this exam.'
        )

        return redirect('student_join_exam')

    return render(
        request,
        'students/exam_waiting.html',
        {
            'participant': participant,
            'exam': participant.exam,
        }
    )

def _submitted_url(exam_id):
    return reverse('student_exam_submitted', args=[exam_id])


def _error(message, status):
    return JsonResponse({'success': False, 'error': message}, status=status)


@role_required('student')
def exam_timer_status(request, exam_id):
    participant = ConductedExamParticipant.objects.select_related('exam').filter(
        exam_id=exam_id, student=request.user,
    ).first()
    if not participant or participant.status == 'joined':
        return _error('Exam is not active.', 403)
    exam = participant.exam
    if participant.status in FINAL_STATUSES:
        remaining = 0
    elif exam.status != 'ongoing' or not exam.ends_at:
        return _error('Exam is not active.', 409)
    else:
        remaining = max(0, ceil((exam.ends_at - timezone.now()).total_seconds()))
        if not remaining:
            finalize_conducted_exam(exam_id, request.user.pk)
    return JsonResponse({
        'success': True, 'expired': remaining == 0, 'remaining_seconds': remaining,
        'redirect_url': _submitted_url(exam_id) if not remaining else None,
    })


@role_required('student')
@require_POST
def auto_submit_exam(request, exam_id):
    try:
        finalize_conducted_exam(exam_id, request.user.pk)
    except (ConductedExam.DoesNotExist, ConductedExamParticipant.DoesNotExist):
        return _error('Exam is not active.', 403)
    except ExamStateError as exc:
        return _error(str(exc), 400)
    return JsonResponse({'success': True, 'redirect_url': _submitted_url(exam_id)})


@role_required('student')
def take_exam(request, exam_id):
    participant = ConductedExamParticipant.objects.select_related('exam').filter(
        exam_id=exam_id, student=request.user,
    ).first()
    if not participant or participant.status == 'joined':
        messages.error(request, 'You cannot access this exam.')
        return redirect('student_join_exam')
    exam = participant.exam
    if participant.status in FINAL_STATUSES:
        return redirect(_submitted_url(exam_id))
    if exam.status != 'ongoing' or not exam.ends_at:
        messages.error(request, 'Exam is not active.')
        return redirect('student_join_exam')

    if request.method == 'POST' or timezone.now() >= exam.ends_at:
        try:
            result = finalize_conducted_exam(
                exam_id, request.user.pk,
                form=request.POST if request.method == 'POST' else None,
            )
        except ExamStateError as exc:
            return _error(str(exc), 400)
        if result.conducted_participant.status == 'auto_submitted':
            messages.warning(request, 'The exam ended. Only previously saved answers were graded.')
        else:
            messages.success(request, 'Your exam has been submitted successfully.')
        return redirect(_submitted_url(exam_id))

    questions = list(exam.exam_questions.order_by('question_order'))
    if not questions:
        messages.error(request, 'This exam has no questions.')
        return redirect('student_join_exam')
    saved = dict(participant.answers.values_list('exam_question_id', 'selected_option'))
    for item in questions:
        item.saved_option = saved.get(item.pk, '')
    return render(request, 'students/take_exam.html', {
        'exam': exam, 'participant': participant, 'exam_questions': questions,
        'remaining_seconds': max(0, ceil((exam.ends_at - timezone.now()).total_seconds())),
    })


@role_required('student')
@require_POST
def save_exam_answer(request, exam_id, exam_question_id):
    choice = request.POST.get('selected_option', '').strip().upper()
    try:
        saved = save_conducted_answer(exam_id, request.user.pk, exam_question_id, choice)
    except (ConductedExam.DoesNotExist, ConductedExamParticipant.DoesNotExist):
        return _error('Exam is not active.', 403)
    except ConductedExamQuestion.DoesNotExist:
        return _error('Question not found.', 404)
    except ExamStateError as exc:
        return _error(str(exc), 400)
    if not saved:
        return JsonResponse({
            'success': False, 'error': 'Exam closed. Late changes were rejected.',
            'redirect_url': _submitted_url(exam_id),
        }, status=409)
    return JsonResponse({'success': True, 'selected_option': choice})


@role_required('student')
def exam_waiting_status(request, exam_id):

    participant = ConductedExamParticipant.objects.filter(
        exam_id=exam_id,
        student=request.user,
    ).select_related('exam').first()

    if participant is None:

        return JsonResponse(
            {
                'success': False,
                'error': 'You have not joined this exam.'
            },
            status=403
        )


    exam = participant.exam


    return JsonResponse(
        {
            'success': True,
            'exam_status': exam.status,
        }
    )


@role_required('student')
def exam_submitted(request, exam_id):

    participant = ConductedExamParticipant.objects.filter(
        exam_id=exam_id,
        student=request.user,
        status__in=[
            'submitted',
            'auto_submitted',
        ],
    ).select_related('exam').first()

    if participant is None:

        messages.error(
            request,
            'Exam submission not found.'
        )

        return redirect(
            'student_join_exam'
        )

    return render(
        request,
        'students/exam_submitted.html',
        {
            'exam': participant.exam,
        }
    )