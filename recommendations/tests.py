from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.constants import QUESTIONS_PER_TEST
from exams.models import ExamAnswer, ExamAttempt
from exams.services.submission import update_student_progress_after_attempt
from exams.tests import make_questions
from results.services import get_or_create_practice_result
from students.models import StudentProgress
from subjects.models import Topic
from teachers.test_helpers import ExamFixture
from .services import get_recommendations


class RecommendationTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)
        for level in (1, 2):
            make_questions(self.topic.subject, self.topic, level, QUESTIONS_PER_TEST, self.teacher)

    def submit(self, accuracy, level=1):
        now = timezone.now()
        attempt = ExamAttempt.objects.create(
            topic=self.topic, student=self.student, status='submitted',
            test_number=level, start_time=now, end_time=now, accuracy=accuracy,
        )
        update_student_progress_after_attempt(attempt)
        return get_or_create_practice_result(attempt)

    def test_new_student_gets_only_available_level_one_without_writing_progress(self):
        cards = get_recommendations(self.student)
        self.assertEqual([card['test_number'] for card in cards], [1])
        self.assertFalse(StudentProgress.objects.exists())
        self.topic.question_set.filter(difficulty_level=1, is_global=True).update(status='pending')
        self.assertEqual(get_recommendations(self.student), [])
        self.assertContains(self.client.get(reverse('student_recommendations')), 'Browse practice topics')

    def test_threshold_and_latest_result(self):
        self.submit(74.99)
        self.assertEqual(get_recommendations(self.student)[0]['test_number'], 1)
        latest = self.submit(75)
        card = get_recommendations(self.student)[0]
        self.assertEqual(card['test_number'], 2)
        self.assertEqual(card['result_id'], latest.pk)
        self.submit(40, level=2)
        self.assertEqual(get_recommendations(self.student)[0]['test_number'], 2)
        StudentProgress.objects.update(highest_unlocked_test=1)
        self.assertEqual(get_recommendations(self.student)[0]['test_number'], 1)

    def test_weak_topic_and_review_link_on_both_pages(self):
        other = Topic.objects.create(name='Addition', subject=self.topic.subject)
        make_questions(other.subject, other, 1, QUESTIONS_PER_TEST, self.teacher)
        for _ in range(5):
            result = self.submit(45)
        ExamAnswer.objects.create(attempt=result.practice_attempt, question=self.items[0].question,
                                  question_order=7, selected_option='B', is_correct=False)
        for route in ('student_recommendations', 'student_dashboard'):
            response = self.client.get(reverse(route))
            self.assertEqual(response.context['recommendations'][0]['topic'], self.topic)
            self.assertContains(response, 'Weak topic')
            self.assertContains(response, 'Redo Q7')
            self.assertContains(response, reverse('result_detail', args=[result.pk]))
            self.assertContains(response, reverse('practice_instructions', args=[self.topic.pk, 1]))
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('student_recommendations')).status_code, 403)

    def test_archived_or_unavailable_content_is_never_suggested_for_practice(self):
        result = self.submit(50)
        self.topic.question_set.update(is_active=False)
        card = get_recommendations(self.student)[0]
        self.assertIsNone(card['test_number'])
        self.assertEqual(card['result_id'], result.pk)
        Topic.objects.filter(pk=self.topic.pk).update(is_active=False)
        self.assertEqual(get_recommendations(self.student), [])
