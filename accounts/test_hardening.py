from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .forms import ProfileEditForm, StudentRegisterForm, TeacherRegisterForm
from .models import User


class AccountAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('root', 'admin@example.org')
        self.teacher = User.objects.create_user('staff', 'staff@example.org', role='teacher')

    def test_superuser_and_staff_navigation(self):
        self.assertEqual(self.admin.role, 'admin')
        self.assertTrue(self.admin.is_staff)
        staff_admin = User.objects.create_user('manager', role='admin', is_staff=True)
        admin_url = reverse('admin:index')
        for user in (self.admin, staff_admin):
            with self.subTest(username=user.username):
                self.client.force_login(user)
                page = self.client.get(reverse('admin_dashboard'))
                self.assertTemplateUsed(page, 'partials/sidebar.html', count=2)
                self.assertContains(
                    page,
                    f'<a class="nav-link" href="{admin_url}">'
                    '<i class="bi bi-gear" aria-hidden="true"></i><span>Django Admin</span></a>',
                    count=2, html=True,
                )
                self.assertEqual(
                    [link['url'] for link in page.context['portal_links'][-3:]],
                    [reverse('notification_list'), admin_url, reverse('profile')],
                )
                self.assertEqual(self.client.get(admin_url).status_code, 200)

    def test_non_staff_admin_has_no_django_admin_link(self):
        self.client.force_login(User.objects.create_user('portal', role='admin'))
        page = self.client.get(reverse('admin_dashboard'))
        self.assertNotContains(page, 'Django Admin')
        self.assertNotContains(page, f'href="{reverse("admin:index")}"')
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 302)

    def test_revocation_blocks_existing_sessions_including_shared_pages(self):
        for route in ('teacher_dashboard', 'teacher_create_exam', 'question_list',
                      'subject_list', 'profile', 'password_change'):
            with self.subTest(route=route):
                self.teacher.is_approved = True
                self.teacher.save()
                self.client.force_login(self.teacher)
                self.teacher.is_approved = False
                self.teacher.save()
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)
                self.assertNotIn('_auth_user_id', self.client.session)

    def test_rejected_accounts_are_not_pending(self):
        User.objects.create_user('pending', role='teacher', is_approved=False)
        User.objects.create_user('rejected', role='teacher', is_approved=False, is_active=False)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin_dashboard')).context['pending_teachers'], 1)

    def test_email_case_variants_are_rejected_except_own_address(self):
        data = {'email': ' ADMIN@example.ORG ', 'username': 'other',
                'password1': 'LongSecret789!', 'password2': 'LongSecret789!'}
        for form in (StudentRegisterForm(data), TeacherRegisterForm(data),
                     ProfileEditForm(data, instance=self.teacher)):
            self.assertIn('email', form.errors)
        self.assertTrue(ProfileEditForm(data, instance=self.admin).is_valid())
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('other', 'ADMIN@example.org')

    def test_admin_cannot_add_empty_certificate(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(reverse('admin:certificates_certificate_add'), {}).status_code, 403)
