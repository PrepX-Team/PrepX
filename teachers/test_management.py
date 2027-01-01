from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from questions.models import Question
from .models import ConductedExam, ConductedExamQuestion
from .test_helpers import ExamFixture


class ExamManagementTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.teacher)
        self.draft = ConductedExam.objects.create(teacher=self.teacher, exam_name='Draft A', duration_minutes=30)
        self.item = ConductedExamQuestion.objects.create(
            exam=self.draft, question=self.items[0].question, marks=2, question_order=1,
        )
        self.edit = reverse('teacher_edit_draft', args=[self.draft.pk])
        self.delete = reverse('teacher_delete_draft', args=[self.draft.pk])
        self.list_url = reverse('teacher_exam_list')

    def test_status_navigation_and_filters_are_owner_scoped(self):
        other = User.objects.create_user(username='second', role='teacher')
        ConductedExam.objects.create(teacher=other, exam_name='Other paper', duration_minutes=1)
        for status in ('completed', 'waiting'):
            ConductedExam.objects.create(
                teacher=self.teacher, exam_name=status.title(), duration_minutes=1, status=status,
            )
        response = self.client.get(self.list_url)
        for label in ('Return to waiting room', 'Resume setup', 'Open live monitor', 'View results'):
            self.assertContains(response, label)
        self.assertNotContains(response, 'Other paper')
        response = self.client.get(self.list_url, {'status': 'draft'})
        self.assertContains(response, 'Draft A')
        self.assertNotContains(response, 'Open live monitor')
        self.assertEqual(self.client.get(self.list_url, {'status': 'missing'}).status_code, 400)
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.delete).status_code, 404)
        self.assertEqual(self.client.get(self.edit).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.post(self.delete).status_code, 403)

    def test_resume_and_edit_keeps_questions_then_deletes_only_draft(self):
        self.assertContains(self.client.get(self.edit), 'Draft A')
        response = self.client.post(self.edit, {'exam_name': 'Updated', 'duration_minutes': 15})
        self.assertRedirects(response, reverse('teacher_select_exam_questions', args=[self.draft.pk]))
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.exam_name, 'Updated')
        self.assertEqual(self.draft.exam_questions.get(), self.item)
        self.assertEqual(self.client.get(self.delete).status_code, 405)
        self.assertRedirects(self.client.post(self.delete), self.list_url)
        self.assertFalse(ConductedExam.objects.filter(pk=self.draft.pk).exists())
        self.assertTrue(Question.objects.filter(pk=self.item.question_id).exists())

    def test_stale_delete_or_edit_after_launch_is_blocked(self):
        self.client.post(reverse('teacher_launch_exam', args=[self.draft.pk]))
        self.assertEqual(self.client.post(self.delete).status_code, 403)
        self.assertEqual(self.client.post(self.edit, {'exam_name': 'Tampered', 'duration_minutes': 3}).status_code, 403)
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, 'waiting')
        self.assertEqual(self.draft.exam_name, 'Draft A')
        for status in ('ongoing', 'completed', 'draft'):
            self.exam.status = status
            self.exam.save()
            url = reverse('teacher_delete_draft', args=[self.exam.pk])
            self.assertEqual(self.client.post(url).status_code, 403)
