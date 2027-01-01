from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from certificates.models import Certificate
from exams.models import ExamAttempt
from feedback.models import Feedback
from notifications.models import Notification
from questions.models import Question
from results.models import Result
from teachers.models import ConductedExam


@override_settings(DEBUG=True)
class DemoTests(TestCase):
    def seed(self):
        output = StringIO()
        call_command('seed_demo', stdout=output)
        return output.getvalue()

    @override_settings(DEBUG=False)
    def test_disabled_outside_development(self):
        with self.assertRaises(CommandError):
            self.seed()
        self.assertFalse(User.objects.exists())

    def test_existing_accounts_are_never_claimed(self):
        original = User.objects.create_user('DEMO_STUDENT', first_name='Original')
        with self.assertRaises(CommandError):
            self.seed()
        self.assertEqual(User.objects.get().pk, original.pk)
        self.assertFalse(Group.objects.exists())
        self.assertFalse(Question.objects.exists())

    def test_demo_is_complete_and_repeat_run_preserves_data(self):
        existing = User.objects.create_user('existing')
        first = self.seed()
        models = (User, Question, ExamAttempt, Result, Certificate, Feedback, Notification, ConductedExam)
        before = [model.objects.count() for model in models]
        learner = User.objects.get(username='demo_student')
        self.assertTrue(learner.check_password(first.strip().split()[-1]))
        password = learner.password
        self.assertNotIn('password (shown once)', self.seed())
        learner.refresh_from_db()
        self.assertEqual(learner.password, password)
        self.assertEqual(before, [model.objects.count() for model in models])
        self.assertFalse(existing.notifications.exists())
        self.assertFalse(User.objects.filter(is_superuser=True).exists())
        self.assertFalse(User.objects.get(username='demo_peer_01').has_usable_password())
        self.assertEqual(learner.certificates.get().topic_name, 'Average')
        self.assertTrue(learner.notifications.filter(kind='certificate').exists())
        self.assertEqual(learner.feedback_reports.count(), 2)
        exam = ConductedExam.objects.get(status='completed')
        self.assertEqual(exam.participants.filter(result__isnull=False).count(), 16)
        self.assertTrue(exam.teacher.is_approved)
        self.client.force_login(learner)
        response = self.client.get(reverse('student_analytics'))
        self.assertContains(response, 'chart.umd.js')
        self.assertContains(response, '<canvas', count=2)
        scores, topics = response.context['charts']
        self.assertEqual(len(scores['points']), 12)
        self.assertEqual(scores['points'][-1]['value'], 20)
        self.assertEqual(len(topics['points']), 6)
        self.client.force_login(exam.teacher)
        response = self.client.get(reverse('teacher_previous_exam_monitor', args=[exam.pk]))
        distribution, questions = response.context['charts']
        self.assertEqual(sum(row['value'] for row in distribution['points']), 16)
        self.assertEqual(questions['points'][0]['value'], 93.75)
        self.assertContains(response, 'View chart data', count=2)

    def test_empty_analytics_and_report_have_readable_fallbacks(self):
        student = User.objects.create_user('blank')
        teacher = User.objects.create_user('teacher', role='teacher')
        self.client.force_login(student)
        page = self.client.get(reverse('student_analytics'))
        self.assertContains(page, 'No analytics data yet')
        self.assertNotContains(page, '<canvas')
        exam = ConductedExam.objects.create(
            teacher=teacher, exam_name='Empty', duration_minutes=20, status='completed',
        )
        self.client.force_login(teacher)
        page = self.client.get(reverse('teacher_previous_exam_monitor', args=[exam.pk]))
        self.assertContains(page, 'No finalized data', count=2)
        self.assertNotContains(page, '<canvas')
