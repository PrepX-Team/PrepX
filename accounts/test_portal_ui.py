from pathlib import Path

from django.conf import settings
from django.template.loader import get_template
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from exams.models import ExamAttempt
from feedback.models import Feedback
from results.services import finish_conducted_exam
from teachers.models import ConductedExam
from teachers.test_helpers import ExamFixture


class PortalTests(ExamFixture, TestCase):
    def test_teacher_dashboard_scopes_counts_and_reports(self):
        other = User.objects.create_user('another', role='teacher')
        private = ConductedExam.objects.create(teacher=other, duration_minutes=5, exam_name='Unrelated')
        Feedback.objects.create(student=self.student, exam=private, category='exam', message='Private report')
        Feedback.objects.create(student=self.student, category='general', message='Visible report')
        self.client.force_login(self.teacher)
        page = self.client.get(reverse('teacher_dashboard'))
        self.assertEqual(page.context['exam_counts']['ongoing'], 1)
        self.assertEqual(page.context['exam_counts']['draft'], 0)
        self.assertContains(page, 'Visible report')
        self.assertNotContains(page, 'Private report')
        finish_conducted_exam(self.exam.pk, self.teacher.pk)
        page = self.client.get(reverse('teacher_dashboard'))
        self.assertContains(page, '1 / 1 submitted')
        self.assertContains(page, reverse('teacher_previous_exam_monitor', args=[self.exam.pk]))

    def test_admin_status_and_approval_links(self):
        applicant = User.objects.create_user('applicant', role='teacher', is_approved=False)
        self.client.force_login(User.objects.create_superuser('admin'))
        page = self.client.get(reverse('admin_dashboard'))
        self.assertContains(page, f'#teacher-{applicant.pk}')
        self.assertEqual(page.context['exam_counts']['ongoing'], 1)
        self.assertNotContains(page, reverse('teacher_exam_list'))

    def test_student_score_trend_and_contextual_navigation(self):
        self.client.force_login(self.student)
        now = timezone.now()
        ExamAttempt.objects.create(student=self.student, topic=self.topic, test_number=1,
                                   status='submitted', score=16, accuracy=80, start_time=now, end_time=now)
        self.assertContains(self.client.get(reverse('student_dashboard')), '16.0 <small>/ 20</small>')
        self.assertContains(self.client.get(reverse('student_analytics')), 'Insufficient data')
        instructions = self.client.get(reverse('practice_instructions', args=[self.topic.pk, 1]))
        self.assertContains(instructions, '75% accuracy')
        self.assertContains(instructions, '30 minutes')
        self.assertContains(instructions, f'href="{reverse("practice_home")}" aria-current="page"')

    def test_exam_review_and_penalties_without_cdn(self):
        self.client.force_login(self.student)
        waiting = self.client.get(reverse('student_exam_waiting', args=[self.exam.pk]))
        self.assertContains(waiting, '0.50 marks per wrong answer')
        self.assertContains(waiting, '10 minutes')
        page = self.client.get(reverse('student_take_exam', args=[self.exam.pk]))
        self.assertContains(page, 'id="answer-save-status"')
        self.assertContains(page, '<dialog id="submitModal"')
        self.assertContains(page, 'js/conducted_exam.js')
        self.assertNotContains(page, 'cdn.jsdelivr.net')
        self.assertNotContains(page, 'Original reason')

    def test_templates_compile(self):
        for template in (settings.BASE_DIR / 'templates').rglob('*.html'):
            with self.subTest(template=template.name):
                get_template(template.relative_to(settings.BASE_DIR / 'templates').as_posix())
