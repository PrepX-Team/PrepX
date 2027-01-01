from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from notifications.services import results_released
from core.locking import exam_transaction
from teachers.locking import locked_exam
from teachers.models import ConductedExamAnswer

from django.db.models import Count, Q
from .models import Result, percentage


def get_or_create_practice_result(attempt):
    """
    Create or retrieve the finalized Result for a
    Phase 3 practice attempt.

    The ExamAttempt remains the authoritative source
    for score and accuracy.
    """

    if attempt.status != 'submitted':
        raise ValueError(
            "Cannot create a Result for an unfinalized attempt."
        )

    if attempt.end_time is None:
        raise ValueError(
            "Cannot create a Result without a finalized end time."
        )

    with transaction.atomic():
        result, _ = Result.objects.get_or_create(
            practice_attempt=attempt,
            defaults={
                'student': attempt.student,
                'finalized_at': attempt.end_time,
            },
        )

    return result


def get_or_create_conducted_result(participant):
    """
    Create or retrieve the finalized Result for a
    Phase 4 conducted-exam participant.

    The ConductedExamParticipant remains the authoritative
    source for score and total marks.
    """

    if participant.status not in (
        'submitted',
        'auto_submitted',
    ):
        raise ValueError(
            "Cannot create a Result for an unfinalized participation."
        )

    if participant.submitted_at is None:
        raise ValueError(
            "Cannot create a Result without a submission time."
        )

    with transaction.atomic():
        result, _ = Result.objects.get_or_create(
            conducted_participant=participant,
            defaults={
                'student': participant.student,
                'finalized_at': participant.submitted_at,
            },
        )

    return result


FINAL_STATUSES = ('submitted', 'auto_submitted')


class ExamStateError(ValueError):
    """The requested transition is unavailable for this participant."""


def _finalize_locked(exam, participant, now, *, form=None):
    """Caller holds the exam lock. A missing form means grade saved answers."""
    if participant.status in FINAL_STATUSES:
        return get_or_create_conducted_result(participant)
    if participant.status != 'ongoing' or exam.status != 'ongoing' or not exam.ends_at:
        raise ExamStateError('Exam is not active.')

    if now >= exam.ends_at:
        form = None
    submitted_at = min(now, exam.ends_at)
    saved = {a.exam_question_id: a for a in participant.answers.all()}
    score = total = Decimal('0')
    new, changed = [], []
    for item in exam.exam_questions.all():
        total += item.paper_marks
        answer = saved.get(item.pk)
        if answer is None:
            answer = ConductedExamAnswer(participant=participant, exam_question=item)
            new.append(answer)
        else:
            changed.append(answer)

        key = f'question_{item.pk}'
        if form is not None and key in form:
            choice = form[key]
            if choice not in ('A', 'B', 'C', 'D'):
                raise ExamStateError('Invalid answer option.')
            if choice != answer.selected_option:
                answer.selected_option = choice
                answer.answered_at = now

        answer.is_correct = None
        answer.marks_obtained = Decimal('0')
        if answer.selected_option:
            answer.is_correct = answer.selected_option == item.snapshot['correct_option']
            if answer.is_correct:
                answer.marks_obtained = item.paper_marks
            elif exam.negative_marking_enabled:
                answer.marks_obtained = -exam.negative_marks
        answer.updated_at = now
        score += answer.marks_obtained

    ConductedExamAnswer.objects.bulk_create(new)
    ConductedExamAnswer.objects.bulk_update(changed, [
        'selected_option', 'answered_at', 'is_correct', 'marks_obtained', 'updated_at',
    ])
    participant.status = 'submitted' if form is not None else 'auto_submitted'
    participant.submitted_at = submitted_at
    participant.score = score
    participant.total_marks = total
    participant.save(update_fields=[
        'status', 'submitted_at', 'score', 'total_marks', 'updated_at',
    ])
    return get_or_create_conducted_result(participant)


@exam_transaction
def finalize_conducted_exam(exam_id, student_id, *, form=None):
    """Manual submission or student timeout. Retries return the original result."""
    exam = locked_exam(pk=exam_id)
    participant = exam.participants.select_for_update().get(student_id=student_id)
    now = timezone.now()
    if participant.status not in FINAL_STATUSES and form is None:
        if not exam.ends_at or now < exam.ends_at:
            raise ExamStateError('Exam time has not expired yet.')
    return _finalize_locked(exam, participant, now, form=form)


@exam_transaction
def save_conducted_answer(exam_id, student_id, question_id, choice):
    exam = locked_exam(pk=exam_id)
    participant = exam.participants.select_for_update().get(student_id=student_id)
    now = timezone.now()
    if participant.status in FINAL_STATUSES:
        return False
    if participant.status != 'ongoing' or exam.status != 'ongoing' or not exam.ends_at:
        raise ExamStateError('Exam is not active.')
    if now >= exam.ends_at:
        _finalize_locked(exam, participant, now)
        return False  # Commit expiry before returning a conflict to the client.
    if choice not in ('A', 'B', 'C', 'D'):
        raise ExamStateError('Invalid option.')
    item = exam.exam_questions.get(pk=question_id)
    participant.answers.update_or_create(
        exam_question=item, defaults={'selected_option': choice, 'answered_at': now},
    )
    return True


@exam_transaction
def finish_conducted_exam(exam_id, teacher_id, *, timeout_only=False):
    """Settle the entire room. Only the teacher's explicit close releases review."""
    exam = locked_exam(pk=exam_id, teacher_id=teacher_id)
    if exam.status == 'completed':
        return
    if exam.status != 'ongoing' or not exam.ends_at:
        raise ExamStateError('This exam is not currently ongoing.')
    now = timezone.now()
    if timeout_only and now < exam.ends_at:
        return
    participants = exam.participants.select_for_update().filter(status='ongoing')
    for participant in participants:
        _finalize_locked(exam, participant, now)
    if not timeout_only:
        # Include historical or interrupted submissions, without regrading them.
        for participant in exam.participants.filter(
            status__in=FINAL_STATUSES, submitted_at__isnull=False, result__isnull=True,
        ):
            get_or_create_conducted_result(participant)
        exam.status = 'completed'
        exam.save(update_fields=['status', 'updated_at'])
        results_released(exam)


def _format_duration(duration):
    total_seconds = int(duration.total_seconds())
    minutes, seconds = divmod(total_seconds, 60)

    if minutes:
        return f'{minutes} min {seconds:02d} sec'

    return f'{seconds} sec'


def get_conducted_exam_leaderboard(exam):
    question_count = exam.exam_questions.count()
    participants = list(
        exam.participants.filter(
            status__in=['submitted', 'auto_submitted'],
            started_at__isnull=False,
            submitted_at__isnull=False,
        ).select_related('student').annotate(
            correct_count=Count('answers', filter=Q(answers__is_correct=True)),
        )
    )

    participants.sort(
        key=lambda p: (
            -p.score,
            p.submitted_at - p.started_at,
            p.pk,
        )
    )

    return [
        {
            'rank': rank,
            'participant': participant,
            'score_percentage': percentage(participant.score, participant.total_marks),
            'accuracy': percentage(participant.correct_count, question_count),
            'time_taken': _format_duration(
                participant.submitted_at
                - participant.started_at
            ),
        }
        for rank, participant in enumerate(
            participants,
            start=1,
        )
    ]


def get_conducted_exam_summary(leaderboard):
    if not leaderboard:
        return {
            'students': 0,
            'average_score': 0,
            'highest_score': 0,
            'lowest_score': 0,
        }

    scores = [
        item['participant'].score
        for item in leaderboard
    ]

    return {
        'students': len(scores),
        'average_score': round(
            sum(scores) / len(scores),
            2,
        ),
        'highest_score': max(scores),
        'lowest_score': min(scores),
    }