from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import User
from django.utils import timezone
from exams.models import ExamAttempt
from results.services import get_or_create_practice_result
from .models import Subject, Topic


class SubjectTopicTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser('adm', 'a@x.com', 'pass12345', role='admin')
        self.teacher = User.objects.create_user('tch', 't@x.com', 'pass12345', role='teacher', is_approved=True)
        self.student = User.objects.create_user('std', 's@x.com', 'pass12345', role='student', is_approved=True)

    def test_admin_can_create_subject(self):
        self.client.login(username='adm', password='pass12345')
        response = self.client.post(reverse('add_subject'), {'name': 'QA'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Subject.objects.filter(name='QA').exists())

    def test_approved_teacher_can_create_subject(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse('add_subject'), {'name': 'Arithmetic'})
        self.assertRedirects(response, reverse('subject_list'))
        self.assertTrue(Subject.objects.filter(name='Arithmetic').exists())

    def test_student_cannot_create_subject(self):
        self.client.login(username='std', password='pass12345')
        response = self.client.get(reverse('add_subject'))
        self.assertEqual(response.status_code, 403)

    def test_duplicate_subject_case_insensitive_rejected(self):
        Subject.objects.create(name='QA')
        self.client.login(username='adm', password='pass12345')
        response = self.client.post(reverse('add_subject'), {'name': 'qa'})
        self.assertEqual(Subject.objects.filter(name__iexact='qa').count(), 1)

    def test_duplicate_topic_case_insensitive_rejected(self):
        qa = Subject.objects.create(name='QA')
        Topic.objects.create(subject=qa, name='Average')
        with self.assertRaises(Exception):
            Topic.objects.create(subject=qa, name='average')  # case-insensitive dup

    def test_duplicate_topic_name_different_subject_allowed(self):
        qa = Subject.objects.create(name='QA')
        lr = Subject.objects.create(name='LR')
        Topic.objects.create(subject=qa, name='Puzzles')
        Topic.objects.create(subject=lr, name='Puzzles')  # should succeed — different subjects
        self.assertEqual(Topic.objects.filter(name='Puzzles').count(), 2)

    def test_topic_lifecycle_preserves_historical_results_and_parent(self):
        self.client.force_login(self.teacher)
        subject = Subject.objects.create(name='Mathematics')
        other = Subject.objects.create(name='Science')
        self.assertRedirects(self.client.post(reverse('add_topic'), {
            'subject': subject.pk, 'name': 'Numbers',
        }), reverse('subject_list'))
        topic = subject.topics.get()
        now = timezone.now()
        attempt = ExamAttempt.objects.create(
            student=self.student, topic=topic, test_number=1,
            start_time=now, end_time=now, status='submitted', score=16, accuracy=80,
        )
        result = get_or_create_practice_result(attempt)
        self.client.post(reverse('edit_topic', args=[topic.pk]), {'subject': other.pk, 'name': 'Integers'})
        topic.refresh_from_db()
        self.assertEqual(topic.subject, subject)
        self.assertEqual(topic.name, 'Integers')
        deactivate = reverse('deactivate_topic', args=[topic.pk])
        restore = reverse('restore_topic', args=[topic.pk])
        self.assertEqual(self.client.get(deactivate).status_code, 405)
        self.assertRedirects(self.client.post(deactivate), reverse('subject_list'))
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse('subject_list')), 'Integers')
        self.assertEqual(self.client.post(restore).status_code, 403)
        self.assertEqual(self.client.get(reverse('topics_by_subject_api'), {'subject_id': subject.pk}).json(), [])
        self.assertContains(self.client.get(reverse('result_detail', args=[result.pk])), 'Integers')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(restore).status_code, 405)
        self.assertRedirects(self.client.post(restore), reverse('subject_list'))
        self.assertTrue(subject.topics.get().is_active)
        result.refresh_from_db()
        self.assertEqual(result.score, 16)

    def test_restore_parent_keeps_individually_deactivated_topics_hidden(self):
        self.client.force_login(self.teacher)
        subject = Subject.objects.create(name='History')
        topic = Topic.objects.create(subject=subject, name='Modern')
        Topic.objects.create(subject=subject, name='Ancient', is_active=False)
        api = reverse('topics_by_subject_api')
        self.client.post(reverse('delete_subject', args=[subject.pk]))
        self.assertEqual(self.client.get(api, {'subject_id': subject.pk}).json(), [])
        self.assertContains(self.client.get(reverse('subject_list')), 'Restore subject')
        self.client.post(reverse('restore_subject', args=[subject.pk]))
        self.assertEqual(self.client.get(api, {'subject_id': subject.pk}).json(),
                         [{'id': topic.pk, 'name': 'Modern'}])
