from django.db.models import Count, Q
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from accounts.decorators import role_required

from .models import Result
from .services import (
    get_conducted_exam_leaderboard,
    _format_duration,
)


@role_required('student')
def result_list(request):
    results = (
        Result.objects
        .filter(student=request.user)
        .select_related(
            'practice_attempt__topic__subject',
            'conducted_participant__exam',
        )
        .annotate(
            question_count=Count('conducted_participant__exam__exam_questions', distinct=True),
            correct_count=Count('conducted_participant__answers', distinct=True,
                                filter=Q(conducted_participant__answers__is_correct=True)),
        )
        .order_by('-finalized_at')
    )

    page_obj = Paginator(results, 10).get_page(
        request.GET.get('page')
    )

    return render(
        request,
        'results/list.html',
        {
            'page_obj': page_obj,
        },
    )


@role_required('student')
def result_detail(request, result_id):
    result = get_object_or_404(
        Result.objects.select_related(
            'practice_attempt__topic__subject',
            'conducted_participant__exam',
        ),
        pk=result_id,
        student=request.user,
    )

    rank = None

    if result.result_type == 'practice':
        answers = (
            result.practice_attempt.answers
            .select_related('question')
            .order_by('question_order')
        )

        context_answers = [
            {
                'order': answer.question_order,
                'question_id': answer.question_id,
                'text': answer.question.question_text,
                'selected': answer.selected_option,
                'correct': answer.question.correct_option,
                'explanation': answer.question.explanation,
                'status': (
                    'correct'
                    if answer.is_correct and answer.selected_option
                    else (
                        'unanswered'
                        if answer.selected_option is None
                        else 'incorrect'
                    )
                ),
            }
            for answer in answers
        ]

        attempt = result.practice_attempt

        title = (
            f'{attempt.topic.subject.name} — '
            f'{attempt.topic.name} — '
            f'Test {attempt.test_number}'
        )

        time_taken = (
            _format_duration(
                attempt.end_time - attempt.start_time
            )
            if attempt.end_time and attempt.start_time
            else None
        )

    else:
        participant = result.conducted_participant
        context_answers = []
        if participant.exam.status == 'completed':
            saved = {answer.exam_question_id: answer for answer in participant.answers.all()}
            for item in participant.exam.exam_questions.all():
                answer = saved.get(item.pk)
                selected = answer.selected_option if answer else None
                context_answers.append({
                    'order': item.question_order,
                    'question_id': item.question_id,
                    'text': item.snapshot['question_text'],
                    'selected': selected,
                    'correct': item.snapshot['correct_option'],
                    'explanation': item.snapshot['explanation'],
                    'status': ('unanswered' if not selected else
                               'correct' if answer.is_correct else 'incorrect'),
                })
            leaderboard = get_conducted_exam_leaderboard(
                participant.exam
            )

            rank = next(
                (
                    item['rank']
                    for item in leaderboard
                    if item['participant'].pk == participant.pk
                ),
                None,
            )

        title = participant.exam.exam_name

        time_taken = (
            _format_duration(
                participant.submitted_at - participant.started_at
            )
            if participant.submitted_at and participant.started_at
            else None
        )

    return render(
        request,
        'results/detail.html',
        {
            'result': result,
            'title': title,
            'answers': context_answers,
            'time_taken': time_taken,
            'rank': rank,
        },
    )