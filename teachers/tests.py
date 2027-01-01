from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from accounts.models import User
from results.models import Result
from results.services import finalize_conducted_exam, finish_conducted_exam
from .models import ConductedExamParticipant
from .reporting import build_exam_report
from .test_helpers import ExamFixture


class TeacherIntegrityTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.teacher)
        self.end = reverse('teacher_end_exam', args=[self.exam.pk])

    def test_termination_grades_saved_and_preserves_submitted(self):
        first = finalize_conducted_exam(self.exam.pk, self.student.pk, form=self.form)
        other = User.objects.create_user(username='second')
        participant = ConductedExamParticipant.objects.create(
            exam=self.exam, student=other, status='ongoing', started_at=self.exam.started_at,
        )
        participant.answers.create(exam_question=self.items[0], selected_option='B')
        self.client.post(self.end)
        self.client.post(self.end)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.status, 'completed')
        self.assertEqual(Result.objects.count(), 2)
        self.assertEqual(Result.objects.get(pk=first.pk).score, Decimal('2.50'))
        result = Result.objects.get(student=other)
        self.assertEqual(result.conducted_participant.status, 'auto_submitted')
        self.assertEqual(result.score_percentage, Decimal('-12.50'))
        self.assertEqual(result.accuracy, 0)
        rows = build_exam_report(self.exam)['rows']
        self.assertEqual(rows[1]['accuracy'], result.accuracy)
        self.assertEqual(rows[1]['score_percentage'], result.score_percentage)
        self.assertEqual(rows[0]['accuracy'], 50)
        self.assertEqual(rows[0]['score_percentage'], Decimal('62.50'))

    def test_teacher_timeout_caps_completion(self):
        self.expire()
        self.client.post(self.end)
        self.assertEqual(Result.objects.get().finalized_at, self.exam.ends_at)

    def test_termination_rolls_back_on_result_failure(self):
        with patch('results.services.get_or_create_conducted_result', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                finish_conducted_exam(self.exam.pk, self.teacher.pk)
        self.participant.refresh_from_db()
        self.assertEqual(self.participant.status, 'ongoing')
        self.assertFalse(self.participant.answers.exists())

    def test_launch_freezes_paper_and_rejects_later_replacement(self):
        self.exam.status = 'draft'
        self.exam.save()
        self.exam.exam_questions.update(snapshot={})
        self.participant.status = 'joined'
        self.participant.save()
        self.client.post(reverse('teacher_launch_exam', args=[self.exam.pk]))
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.status, 'waiting')
        selection = reverse('teacher_select_exam_questions', args=[self.exam.pk])
        self.assertEqual(self.client.post(selection, {'questions': [self.items[0].question_id]}).status_code, 403)
        self.client.post(reverse('teacher_start_exam', args=[self.exam.pk]))
        self.assertEqual(self.client.get(selection).status_code, 403)
        bank = self.items[0].question
        bank.question_text = 'Changed text'
        bank.option_a = 'Changed option'
        bank.correct_option = 'B'
        bank.explanation = 'Changed reason'
        bank.save()
        self.client.force_login(self.student)
        take = reverse('student_take_exam', args=[self.exam.pk])
        response = self.client.get(take)
        self.assertContains(response, 'Original question 1')
        self.assertNotContains(response, 'Changed option')
        self.assertNotContains(response, 'Original reason 1')
        self.client.post(take, self.form)
        result = Result.objects.get()
        self.assertEqual(result.score, Decimal('2.50'))
        finish_conducted_exam(self.exam.pk, self.teacher.pk)
        response = self.client.get(reverse('result_detail', args=[result.pk]))
        self.assertContains(response, 'Original reason 1')
        self.assertNotContains(response, 'Changed text')
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(selection).status_code, 403)
        self.assertEqual(self.exam.exam_questions.count(), 2)

    def test_monitor_names_are_text(self):
        self.student.first_name = '<em>Student</em>'
        self.student.save()
        response = self.client.get(reverse('teacher_exam_monitor', args=[self.exam.pk]))
        self.assertContains(response, '&lt;em&gt;Student&lt;/em&gt;')
        self.assertNotContains(response, 'innerHTML')
        self.assertContains(response, 'element.textContent = text')
        data = self.client.get(reverse('exam_monitor_data', args=[self.exam.pk])).json()
        self.assertEqual(data['participants'][0]['full_name'], self.student.first_name)


class ConcurrentSubmissionTests(ExamFixture, TransactionTestCase):
    def test_teacher_and_student_race_creates_one_consistent_grade(self):
        barrier = Barrier(2)

        def submit(teacher):
            try:
                barrier.wait(timeout=10)
                if teacher:
                    finish_conducted_exam(self.exam.pk, self.teacher.pk)
                else:
                    finalize_conducted_exam(self.exam.pk, self.student.pk, form=self.form)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(submit, [True, False]))
        result = Result.objects.get()
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.status, 'completed')
        self.assertEqual(result.finalized_at, result.conducted_participant.submitted_at)
        self.assertEqual(self.participant.answers.count(), 2)
        self.assertEqual(result.score, sum(a.marks_obtained for a in self.participant.answers.all()))
        self.assertIn((result.conducted_participant.status, result.score),
                      [('submitted', Decimal('2.50')), ('auto_submitted', 0)])
