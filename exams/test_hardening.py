from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from subjects.models import Subject, Topic
from .models import ExamAttempt
from .services.practice import start_practice_attempt
from .tests import make_questions


class PracticeInputTests(TestCase):
    def setUp(self):
        student = User.objects.create_user('learner')
        topic = Topic.objects.create(name='Numbers', subject=Subject.objects.create(name='Math'))
        self.attempt = ExamAttempt.objects.create(
            student=student, topic=topic, test_number=1, start_time=timezone.now(), duration=30,
        )
        self.client.force_login(student)
        self.answer = reverse('practice_answer_save', args=[self.attempt.pk])
        self.event = reverse('log_security_event', args=[self.attempt.pk])

    def test_invalid_json_structures_are_client_errors(self):
        for endpoint in (self.answer, self.event):
            for payload in (b'not JSON', b'null', b'[]', b'"text"', b'false', b'123', b'\xff'):
                response = self.client.post(endpoint, payload, content_type='application/json')
                self.assertEqual(response.status_code, 400)
        for value in ([], {}, 1.5, True, '1e10000', 10**40):
            self.assertEqual(self.client.post(self.answer, {'question_id': value},
                                              content_type='application/json').status_code, 400)
            self.assertEqual(self.client.post(self.event, {'event_type': value},
                                              content_type='application/json').status_code, 400)

    def test_expired_and_submitted_events_are_ignored(self):
        self.attempt.start_time -= timezone.timedelta(hours=1)
        self.attempt.save()
        for status in ('in_progress', 'submitted'):
            self.attempt.status = status
            self.attempt.save()
            response = self.client.post(self.event, {'event_type': 'idle'}, content_type='application/json')
            self.assertEqual(response.status_code, 409)
            self.assertEqual(self.attempt.logs.count(), 0)


class ConcurrentPracticeStartTests(TransactionTestCase):
    def test_simultaneous_starts_share_one_complete_attempt(self):
        student = User.objects.create_user('student')
        admin = User.objects.create_superuser('admin')
        subject = Subject.objects.create(name='Math')
        topic = Topic.objects.create(subject=subject, name='Numbers')
        make_questions(subject, topic, 1, 20, admin)
        gate = Barrier(3)

        def start(_):
            try:
                gate.wait(timeout=10)
                return start_practice_attempt(student, topic, 1).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as pool:
            ids = list(pool.map(start, range(3)))
        attempt = ExamAttempt.objects.get()
        self.assertEqual(ids, [attempt.pk] * 3)
        self.assertEqual(attempt.answers.count(), 20)
