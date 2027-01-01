from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from certificates.services import issue_if_eligible
from exams.models import ExamAttempt
from results.services import finish_conducted_exam
from teachers.models import ConductedExam, ConductedExamQuestion
from teachers.test_helpers import ExamFixture
from .models import Notification
from .services import notify


class NotificationTests(ExamFixture, TestCase):
    def test_inbox_badge_read_actions_and_ownership(self):
        notice = notify(self.student, 'feedback', 'Review complete', 'feedback_list')
        notify(self.student, 'certificate', 'New certificate')
        private = notify(self.teacher, 'approved', 'Private notice')
        self.client.force_login(self.student)
        inbox = reverse('notification_list')
        response = self.client.get(inbox)
        self.assertContains(response, 'Notifications, 2 unread')
        self.assertNotContains(response, 'Private notice')
        read = reverse('notification_read', args=[notice.pk])
        all_read = reverse('notification_read_all')
        for url in (read, all_read):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(reverse('notification_read', args=[private.pk])).status_code, 404)
        self.assertRedirects(self.client.post(read, {'open': '1'}), reverse('feedback_list'))
        response = self.client.get(inbox, {'filter': 'unread'})
        self.assertNotContains(response, 'Review complete')
        self.assertContains(response, 'Notifications, 1 unread')
        self.assertRedirects(self.client.post(all_read), inbox)
        self.assertContains(self.client.get(inbox), 'Notifications, 0 unread')
        self.assertIsNone(self.teacher.notifications.get().read_at)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.student)
        self.assertEqual(csrf.post(all_read).status_code, 403)

    def test_approval_and_rejection_record_one_decision_each(self):
        self.client.force_login(User.objects.create_superuser('manager'))
        for action, kind in [('approve_teacher', 'approved'), ('reject_teacher', 'rejected')]:
            teacher = User.objects.create_user(username=action, role='teacher', is_approved=False)
            url = reverse(action, args=[teacher.pk])
            self.assertEqual(self.client.post(url).status_code, 302)
            self.assertEqual(self.client.post(url).status_code, 404)
            self.assertEqual(teacher.notifications.get().kind, kind)

    def test_declined_applicant_can_read_decision_only_with_valid_credentials(self):
        teacher = User.objects.create_user('declined', password='test-pass', role='teacher',
                                           is_approved=False, is_active=False)
        notice = notify(teacher, 'rejected', 'Your teacher application was declined.')
        url = reverse('login')
        wrong = self.client.post(url, {'username': teacher.username, 'password': 'wrong'})
        self.assertNotContains(wrong, notice.message)
        correct = self.client.post(url, {'username': teacher.username, 'password': 'test-pass'})
        self.assertContains(correct, notice.message)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_publication_without_key_and_release_only_to_participants(self):
        other = User.objects.create_user(username='nonparticipant')
        inactive = User.objects.create_user(username='inactive', is_active=False)
        draft = ConductedExam.objects.create(teacher=self.teacher, exam_name='Final', duration_minutes=10)
        ConductedExamQuestion.objects.create(exam=draft, question=self.items[0].question,
                                             marks=1, question_order=1)
        self.client.force_login(self.teacher)
        for _ in range(2):
            self.client.post(reverse('teacher_launch_exam', args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, 'waiting')
        notice = self.student.notifications.get(kind='published')
        self.assertNotIn(draft.exam_key, notice.message + notice.link)
        self.assertEqual(notice.link, reverse('student_join_exam'))
        self.assertFalse(inactive.notifications.exists())
        self.expire()
        finish_conducted_exam(self.exam.pk, self.teacher.pk, timeout_only=True)
        self.assertFalse(Notification.objects.filter(kind='results').exists())
        for _ in range(2):
            finish_conducted_exam(self.exam.pk, self.teacher.pk)
        self.assertFalse(other.notifications.filter(kind='results').exists())
        self.assertEqual(self.student.notifications.get(kind='results').link,
                         reverse('result_detail', args=[self.student.results.get().pk]))

    def test_certificate_sync_is_idempotent(self):
        now = timezone.now()
        for number in range(1, 11):
            ExamAttempt.objects.create(student=self.student, topic=self.topic, test_number=number,
                                       start_time=now, end_time=now, status='submitted')
        for _ in range(2):
            issue_if_eligible(self.student, self.topic)
        self.assertEqual(self.student.notifications.get().kind, 'certificate')
