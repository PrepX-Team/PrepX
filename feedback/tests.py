from django.test import TestCase
from django.urls import reverse

from django.utils import timezone

from accounts.models import User
from exams.models import ExamAttempt, ExamAnswer
from results.services import get_or_create_practice_result
from notifications.models import Notification
from results.services import finalize_conducted_exam, finish_conducted_exam
from teachers.test_helpers import ExamFixture
from .models import Feedback


class FeedbackTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)
        self.url = reverse('feedback_submit')
        self.other = User.objects.create_user(username='peer')

    def test_student_can_follow_general_report_but_not_review_or_view_others(self):
        self.assertContains(self.client.get(self.url), 'Submit feedback')
        response = self.client.post(self.url, {
            'category': 'general', 'message': 'Improve contrast', 'status': 'resolved',
        })
        report = Feedback.objects.get()
        detail = reverse('feedback_detail', args=[report.pk])
        self.assertRedirects(response, detail)
        self.assertEqual(report.status, 'open')
        self.assertEqual(report.student, self.student)
        self.assertEqual(self.client.post(detail, {'status': 'dismissed'}).status_code, 404)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('feedback_list')), 'Improve contrast')
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_review_filters_history_and_resolution_notice(self):
        report = Feedback.objects.create(student=self.student, category='technical', message='Timer froze')
        Feedback.objects.create(student=self.student, category='general', message='Another message')
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        queue = self.client.get(reverse('feedback_list'), {
            'category': 'technical', 'status': 'open', 'search': 'timer',
        })
        self.assertContains(queue, 'Timer froze')
        self.assertNotContains(queue, 'Another message')
        detail = reverse('feedback_detail', args=[report.pk])
        for status, text in [('in_review', 'Investigating'), ('resolved', 'Fixed'), ('resolved', 'Tested')]:
            self.assertRedirects(self.client.post(detail, {'status': status, 'response': text}), detail)
        self.assertEqual(report.updates.count(), 3)
        self.assertEqual(self.student.notifications.get(kind=Notification.Kind.FEEDBACK).link, detail)
        self.client.force_login(self.student)
        response = self.client.get(detail)
        self.assertContains(response, 'Investigating')
        self.assertContains(response, 'Fixed')
        self.assertContains(response, 'Resolved')

    def test_conducted_report_uses_released_paper_and_scopes_review(self):
        finalize_conducted_exam(self.exam.pk, self.student.pk, form=self.form)
        result = self.student.results.get()
        question = self.items[0].question
        data = {'category': 'question', 'message': 'Typo', 'question': question.pk, 'result': result.pk}
        self.client.post(self.url, data)
        self.assertFalse(Feedback.objects.exists())
        finish_conducted_exam(self.exam.pk, self.teacher.pk)
        question.question_text = 'Rewritten'
        question.save()
        self.assertContains(self.client.get(reverse('result_detail', args=[result.pk])),
                            f'question={question.pk}')
        self.client.force_login(self.other)
        self.client.post(self.url, data)
        self.assertFalse(Feedback.objects.exists())
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        report = Feedback.objects.get()
        self.assertEqual(report.exam, self.exam)
        self.assertEqual(report.question_text, 'Original question 1')
        detail = reverse('feedback_detail', args=[report.pk])
        self.client.force_login(User.objects.create_user(username='elsewhere', role='teacher'))
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(detail), 'Original question 1')
        self.client.force_login(User.objects.create_superuser('manager'))
        self.assertRedirects(self.client.post(detail, {'status': 'dismissed'}), detail)
        report.refresh_from_db()
        self.assertEqual(report.status, 'dismissed')

    def test_linked_practice_question_must_belong_to_the_attempt(self):
        now = timezone.now()
        attempt = ExamAttempt.objects.create(
            student=self.student, topic=self.topic, test_number=1, status='submitted',
            start_time=now, end_time=now,
        )
        result = get_or_create_practice_result(attempt)
        question = self.items[0].question
        ExamAnswer.objects.create(attempt=attempt, question=question, question_order=1)
        data = {'category': 'question', 'result': result.pk, 'message': 'Check wording'}
        self.client.post(self.url, {**data, 'question': self.items[1].question_id})
        self.assertFalse(Feedback.objects.exists())
        self.client.post(self.url, {**data, 'question': question.pk})
        self.assertEqual(Feedback.objects.get().question, question)

    def test_question_required_and_private_bank_ids_rejected(self):
        for pk in ('', 'invalid', self.items[0].question_id, '9' * 30):
            response = self.client.post(self.url, {
                'category': 'question', 'question': pk, 'message': 'Typo',
            })
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(Feedback.objects.exists())
