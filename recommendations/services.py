"""Read practice history without creating progress or unlocking tests."""
from collections import defaultdict

from django.db.models import Count, F

from analytics.services import is_weak_topic, topic_analytics
from core.constants import MAX_TEST_NUMBER, MIN_TEST_NUMBER, QUESTIONS_PER_TEST, UNLOCK_PERCENTAGE
from exams.models import ExamAnswer
from questions.models import Question
from results.models import Result
from students.models import StudentProgress
from subjects.models import Topic


def get_recommendations(student, limit=None):
    metrics = {row['topic_id']: row for row in topic_analytics(student)}
    unlocked = dict(StudentProgress.objects.filter(student=student).values_list(
        'topic_id', 'highest_unlocked_test'
    ))
    latest = {}
    history = Result.objects.filter(
        student=student, practice_attempt__student=student, practice_attempt__status='submitted',
        practice_attempt__exam__isnull=True, practice_attempt__topic__isnull=False,
    ).order_by('-finalized_at', '-pk').values(
        'pk', 'practice_attempt_id', 'practice_attempt__topic_id', 'practice_attempt__test_number', 'practice_attempt__accuracy',
    )
    for row in history:
        latest.setdefault(row['practice_attempt__topic_id'], row)

    missed = defaultdict(list)
    mistakes = ExamAnswer.objects.filter(
        attempt_id__in=[row['practice_attempt_id'] for row in latest.values()],
    ).exclude(is_correct=True).order_by('question_order').values_list('attempt_id', 'question_order')
    for attempt_id, number in mistakes:
        missed[attempt_id].append(number)

    pools = Question.objects.filter(
        is_global=True, status='approved', is_active=True, subject__is_active=True,
        topic__is_active=True, subject_id=F('topic__subject_id'),
        difficulty_level__range=(MIN_TEST_NUMBER, MAX_TEST_NUMBER),
    ).order_by().values('topic_id', 'difficulty_level').annotate(size=Count('pk')).filter(
        size__gte=QUESTIONS_PER_TEST
    )
    available = defaultdict(set)
    for pool in pools:
        available[pool['topic_id']].add(pool['difficulty_level'])

    cards = []
    topics = Topic.objects.filter(
        is_active=True, subject__is_active=True, pk__in=set(metrics) | set(available),
    ).select_related('subject')
    for topic in topics:
        metric = metrics.get(topic.pk)
        last = latest.get(topic.pk)
        weak = bool(metric and is_weak_topic(metric))
        ceiling = min(unlocked.get(topic.pk, MIN_TEST_NUMBER), MAX_TEST_NUMBER)
        target = ceiling
        if last:
            level = last['practice_attempt__test_number'] or MIN_TEST_NUMBER
            accuracy = last['practice_attempt__accuracy'] or 0
            passed = accuracy >= UNLOCK_PERCENTAGE
            target = min(ceiling, level + int(passed))
            numbers = missed[last['practice_attempt_id']]
            if weak or not passed:
                label = 'Weak topic' if weak else 'Revision'
                focus = ', '.join(f'Q{n}' for n in numbers[:3])
                review = f'Redo {focus}' if focus else 'Review your answers'
                prompt = f'{review} from Test {level} ({accuracy:g}% accuracy) before practicing again.'
            elif level == MAX_TEST_NUMBER:
                label = 'Consolidate'
                prompt = 'You passed the final test. Revisit difficult questions and explain each step.'
            else:
                label = 'Keep practicing'
                prompt = f'You reached {accuracy:g}% on Test {level}. Try a timed round to build speed.'
        else:
            label = 'Weak topic' if weak else 'Get started'
            prompt = f'Practice {topic.name} and aim for {UNLOCK_PERCENTAGE}% accuracy to unlock the next test.'

        test = max((n for n in available[topic.pk] if n <= target), default=None)
        if not test and not last:
            continue
        cards.append({
            'topic': topic, 'label': label, 'prompt': prompt, 'test_number': test,
            'result_id': last['pk'] if last else None, 'metric': metric, 'weak': weak,
        })
    cards.sort(key=lambda card: (
        not card['weak'], not card['metric'],
        card['metric']['accuracy'] if card['metric'] else 0,
    ))
    return cards[:limit]
