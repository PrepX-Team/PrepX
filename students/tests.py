from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from exams.models import ExamAttempt
from results.models import Result
from teachers.test_helpers import ExamFixture


class StudentSubmissionTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)
        self.take = reverse('student_take_exam', args=[self.exam.pk])
        self.auto = reverse('student_auto_submit_exam', args=[self.exam.pk])
        self.save = reverse('student_save_exam_answer', args=[self.exam.pk, self.items[0].pk])

    def test_manual_grade_review_release_and_repeat(self):
        self.assertEqual(self.client.post(self.take, self.form).status_code, 302)
        result = Result.objects.get()
        self.assertEqual(result.conducted_participant.status, 'submitted')
        self.assertEqual(result.score, Decimal('2.50'))
        self.assertEqual(result.score_percentage, Decimal('62.50'))
        self.assertEqual(result.accuracy, Decimal('50.00'))
        url = reverse('result_detail', args=[result.pk])
        response = self.client.get(url)
        self.assertNotContains(response, 'Original reason')
        self.assertNotContains(response, 'Correct answer:')
        self.assertEqual(response.context['answers'], [])
        self.assertContains(self.client.get(reverse('result_list')), '62.50%')
        self.client.post(self.take, {})
        self.client.post(self.auto)
        self.assertEqual(Result.objects.get().score, Decimal('2.50'))
        self.exam.status = 'completed'
        self.exam.save()
        self.assertContains(self.client.get(url), 'Original reason 1')

    def test_timeout_uses_saved_answers_and_caps_duration(self):
        self.assertEqual(self.client.post(self.auto).status_code, 400)
        self.client.post(self.save, {'selected_option': 'A'})
        self.expire()
        self.assertEqual(self.client.post(self.auto).status_code, 200)
        self.assertEqual(self.client.post(self.auto).status_code, 200)
        result = Result.objects.get()
        self.assertEqual(result.finalized_at, self.exam.ends_at)
        self.assertEqual(result.conducted_participant.submitted_at, self.exam.ends_at)
        self.assertEqual(result.conducted_participant.status, 'auto_submitted')
        self.assertEqual(result.score, 3)
        self.assertEqual(result.accuracy, 50)
        self.assertEqual(self.participant.answers.filter(is_correct=None).count(), 1)

    def test_late_answer_is_rejected_and_finalized(self):
        self.client.post(self.save, {'selected_option': 'B'})
        self.expire()
        response = self.client.post(self.save, {'selected_option': 'A'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Result.objects.get().score, Decimal('-0.50'))
        self.assertEqual(self.participant.answers.get(exam_question=self.items[0]).selected_option, 'B')

    def test_late_manual_form_is_ignored(self):
        self.expire()
        self.assertEqual(self.client.post(self.take, self.form).status_code, 302)
        result = Result.objects.get()
        self.assertEqual(result.score, 0)
        self.assertEqual(result.finalized_at, self.exam.ends_at)
        self.assertEqual(result.conducted_participant.status, 'auto_submitted')

    def test_timer_poll_settles_expired_participant(self):
        self.expire()
        response = self.client.get(reverse('student_exam_timer_status', args=[self.exam.pk]))
        self.assertTrue(response.json()['expired'])
        self.assertEqual(Result.objects.get().finalized_at, self.exam.ends_at)

    def test_invalid_option_rolls_back_all_answers(self):
        self.form[f'question_{self.items[1].pk}'] = 'Z'
        self.assertEqual(self.client.post(self.take, self.form).status_code, 400)
        self.assertFalse(self.participant.answers.exists())
        self.assertFalse(Result.objects.exists())

    def test_backfill_is_idempotent_and_skips_unfinished_attempts(self):
        now = timezone.now()
        self.participant.status = 'submitted'
        self.participant.submitted_at = now
        self.participant.score = 2
        self.participant.save()
        for status in ('submitted', 'in_progress'):
            ExamAttempt.objects.create(student=self.student, topic=self.topic,
                start_time=now, end_time=now, test_number=1, status=status)
        call_command('backfill_results', '--dry-run', stdout=StringIO())
        self.assertFalse(Result.objects.exists())
        for _ in range(2):
            call_command('backfill_results', stdout=StringIO())
        self.assertEqual(Result.objects.filter(finalized_at=now).count(), 2)
        self.assertEqual(Result.objects.get(conducted_participant=self.participant).score, 2)
