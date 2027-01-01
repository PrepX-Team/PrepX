from datetime import timedelta
from django.core.exceptions import ValidationError
from django.test import TestCase
from reportlab.pdfbase.pdfmetrics import stringWidth
from .views import fitted_lines
from django.urls import reverse
from django.utils import timezone
from accounts.models import User
from subjects.models import Subject, Topic
from exams.models import ExamAttempt
from .models import Certificate
from .services import issue_if_eligible


class CertificateTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(username='certstudent', password='TestPass123!', role='student')
        self.other = User.objects.create_user(username='otherstudent', password='TestPass123!', role='student')
        self.subject = Subject.objects.create(name='Certificate subject')
        self.topic = Topic.objects.create(subject=self.subject, name='Certificate topic')

    def complete(self, number, student=None):
        now = timezone.now()
        return ExamAttempt.objects.create(student=student or self.student, topic=self.topic,
            test_number=number, exam=None, status='submitted', start_time=now-timedelta(minutes=5),
            end_time=now, score=20, accuracy=100)

    def test_requires_all_ten_distinct_tests(self):
        for number in range(1, 10):
            self.complete(number)
        self.assertFalse(Certificate.objects.filter(student=self.student).exists())
        self.assertIsNone(issue_if_eligible(self.student, self.topic))
        self.complete(10)
        self.assertEqual(Certificate.objects.filter(student=self.student, topic=self.topic).count(), 1)

    def test_duplicate_attempts_do_not_issue_extra_certificates(self):
        for number in range(1, 11):
            self.complete(number)
        self.complete(10)
        issue_if_eligible(self.student, self.topic)
        self.assertEqual(Certificate.objects.filter(student=self.student, topic=self.topic).count(), 1)

    def test_pdf_private_verification_public(self):
        for number in range(1, 11):
            self.complete(number)
        certificate = Certificate.objects.get(student=self.student, topic=self.topic)
        url = reverse('certificate_pdf', args=[certificate.certificate_id])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.student)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.client.logout()
        self.assertEqual(self.client.get(reverse('certificate_verify', args=[certificate.certificate_id])).status_code, 200)

    def test_conducted_exams_do_not_qualify(self):
        for number in range(1, 10):
            self.complete(number)
        self.assertIsNone(issue_if_eligible(self.student, self.topic))


    def test_pdf_and_verification_use_original_identity(self):
        self.student.first_name = 'Marina'
        self.student.last_name = 'Taylor'
        self.student.save()
        for number in range(1, 11):
            self.complete(number)
        cert = self.student.certificates.get()
        self.client.force_login(self.student)
        url = reverse('certificate_pdf', args=[cert.certificate_id])
        before = self.client.get(url).content
        self.student.first_name = 'Changed'
        self.student.save()
        self.topic.name = 'Renamed'
        self.topic.save()
        self.subject.name = 'Updated'
        self.subject.save()
        self.assertEqual(self.client.get(url).content, before)
        self.client.logout()
        for value in (str(cert.certificate_id).upper(), str(cert.certificate_id).lower()):
            response = self.client.get(f'/certificates/verify/{value}/')
            for original in ('Marina Taylor', 'Certificate topic', 'Certificate subject'):
                self.assertContains(response, original)
        self.assertEqual(self.client.get('/certificates/verify/bad-id/').status_code, 404)
        cert.recipient_name = 'Amended'
        with self.assertRaises(ValidationError):
            cert.save()

    def test_revoked_certificate_stays_invalid_and_reason_is_private(self):
        for number in range(1, 11):
            self.complete(number)
        cert = self.student.certificates.get()
        self.assertEqual(cert.recipient_name, self.student.username)
        self.client.force_login(User.objects.create_superuser('reviewer'))
        response = self.client.post(reverse('admin:certificates_certificate_change', args=[cert.pk]), {
            'is_revoked': 'on', 'revocation_reason': 'Internal review',
        })
        self.assertEqual(response.status_code, 302)
        cert.refresh_from_db()
        revoked_at = cert.revoked_at
        self.assertIsNotNone(revoked_at)
        self.client.logout()
        check = self.client.get(reverse('certificate_verify', args=[str(cert.certificate_id).upper()]))
        self.assertContains(check, 'Certificate Revoked')
        self.assertNotContains(check, 'Certificate Verified')
        self.assertNotContains(check, 'Internal review')
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse('certificate_list')), 'Download PDF')
        self.assertEqual(self.client.get(reverse('certificate_pdf', args=[cert.certificate_id])).status_code, 404)
        cert.refresh_from_db()
        self.assertEqual(cert.revoked_at, revoked_at)
        self.assertTrue(cert.is_revoked)
        cert.is_revoked = False
        with self.assertRaises(ValidationError):
            cert.save()

    def test_long_labels_are_fitted_without_dropping_characters(self):
        for text, preferred, width, height in (
            ('W' * 150 + ' ' + 'M' * 150, 34, 704, 54),
            ('W' * 100, 23, 636, 36),
            ('Subject: ' + 'M' * 100, 13, 700, 24),
        ):
            lines, size = fitted_lines(text, 'Times-Bold', preferred, width, height)
            self.assertEqual(''.join(lines), text)
            self.assertLessEqual(len(lines) * size * 1.12, height)
            self.assertGreaterEqual(size, 9)
            for line in lines:
                self.assertLessEqual(stringWidth(line, 'Times-Bold', size), width)


class CertificateQRTests(TestCase):
    def test_qr_contains_correct_public_verification_url(self):
        from unittest.mock import patch

        student = User.objects.create_user(
            username='qrstudent',
            password='TestPass123!',
            role='student',
        )
        subject = Subject.objects.create(name='QR Test Subject')
        topic = Topic.objects.create(
            subject=subject,
            name='QR Test Topic',
        )
        certificate = Certificate.objects.create(
            student=student,
            topic=topic,
            completed_at=timezone.now(),
        )

        verify_url = reverse(
            'certificate_verify',
            args=[certificate.certificate_id],
        )
        pdf_url = reverse(
            'certificate_pdf',
            args=[certificate.certificate_id],
        )

        self.client.force_login(student)

        with patch('certificates.views.draw_qr') as qr_mock:
            response = self.client.get(pdf_url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF'))

        expected_url = (
            'http://testserver' + verify_url
        )

        qr_mock.assert_called_once()
        self.assertEqual(
            qr_mock.call_args.args[1],
            expected_url,
        )

        self.client.logout()

        verification_response = self.client.get(verify_url)

        self.assertEqual(
            verification_response.status_code,
            200,
        )
        self.assertEqual(
            verification_response.context['certificate'].pk,
            certificate.pk,
        )
