from django.test import TestCase
from django.urls import get_resolver, reverse

from accounts.models import User
from teachers.test_helpers import ExamFixture


class ExamRecoveryTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.exam.exam_key = 'T12345'
        self.exam.save()
        self.client.force_login(self.student)
        self.join = reverse('student_join_exam')
        self.take = reverse('student_take_exam', args=[self.exam.pk])
        self.event = reverse('student_exam_security_event', args=[self.exam.pk])

    def test_rejoin_preserves_answers_start_and_deadline(self):
        item = self.items[0]
        self.participant.answers.create(exam_question=item, selected_option='B')
        self.assertContains(self.client.get(self.join), self.take)
        response = self.client.post(self.join, {'exam_key': ' t12345 '}, follow=True)
        self.assertEqual(response.redirect_chain, [(self.take, 302)])
        self.assertEqual(response.context['exam_questions'][0].saved_option, 'B')
        self.assertEqual(self.exam.participants.get().started_at, self.exam.started_at)
        self.assertEqual(response.context['exam'].ends_at, self.exam.ends_at)

    def test_key_does_not_allow_new_entrants_or_repeat_attempts(self):
        self.client.force_login(User.objects.create_user('other'))
        self.assertNotContains(self.client.get(self.join), self.take)
        self.assertEqual(self.client.post(self.join, {'exam_key': self.exam.exam_key}).status_code, 200)
        self.assertEqual(self.exam.participants.count(), 1)
        self.client.force_login(self.student)
        self.client.post(self.take, self.form)
        self.assertEqual(self.client.post(self.join, {'exam_key': self.exam.exam_key}).status_code, 200)
        self.assertNotContains(self.client.get(self.join), self.take)

    def test_expired_reentry_finalizes_and_hides_link(self):
        self.expire()
        self.assertNotContains(self.client.get(self.join), self.take)
        response = self.client.post(self.join, {'exam_key': self.exam.exam_key}, follow=True)
        self.assertContains(response, 'Exam Submitted Successfully')
        self.participant.refresh_from_db()
        self.assertEqual(self.participant.submitted_at, self.exam.ends_at)

    def test_security_events_stop_at_deadline_and_after_submission(self):
        event = {'event_type': 'tab_switch'}
        self.assertEqual(self.client.post(self.event, event).status_code, 200)
        self.expire()
        self.assertEqual(self.client.post(self.event, event).status_code, 409)
        self.client.post(self.take, self.form)
        self.assertEqual(self.client.post(self.event, event).status_code, 409)
        self.participant.refresh_from_db()
        self.assertEqual(self.participant.violation_count, 1)
        self.assertEqual(self.participant.security_logs.count(), 1)

    def test_security_events_stop_after_early_manual_submission(self):
        self.client.post(self.take, self.form)
        self.assertEqual(self.client.post(self.event, {'event_type': 'tab_switch'}).status_code, 409)
        self.assertFalse(self.participant.security_logs.exists())

    def test_timer_name_is_unique(self):
        routes = [route for group in get_resolver().url_patterns
                  for route in getattr(group, 'url_patterns', [])
                  if getattr(route, 'name', None) == 'student_exam_timer_status']
        self.assertEqual(len(routes), 1)
        self.assertTrue(reverse('student_exam_timer_status', args=[self.exam.pk]).startswith('/students/'))
