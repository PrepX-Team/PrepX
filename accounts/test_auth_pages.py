from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import User


class AuthPageTests(TestCase):
    def test_public_pages_share_the_account_layout(self):
        for name in ('login', 'register_student', 'register_teacher', 'password_reset',
                     'password_reset_done', 'password_reset_complete'):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                self.assertTemplateUsed(page, 'accounts/auth_shell.html')
                self.assertContains(page, 'id="auth-heading"', count=1)
                if name.startswith('register_'):
                    self.assertContains(page, 'class="auth-reveal"', count=2)
                    self.assertContains(page, 'for="id_password2"')

    def test_failed_login_keeps_only_the_escaped_username(self):
        page = self.client.post(reverse('login'), {'username': 'A&B', 'password': 'unsaved-secret'})
        self.assertContains(page, 'value="A&amp;B"')
        self.assertNotContains(page, 'unsaved-secret')
        self.assertContains(page, 'Invalid username or password.')

    def test_password_reset_link_states_and_password_change(self):
        user = User.objects.create_user('learner')
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        invalid = self.client.get(reverse('password_reset_confirm', args=[uid, 'expired']))
        self.assertContains(invalid, reverse('password_reset'))
        self.assertNotContains(invalid, 'name="new_password1"')
        token = default_token_generator.make_token(user)
        valid = self.client.get(reverse('password_reset_confirm', args=[uid, token]), follow=True)
        self.assertContains(valid, 'Set new password')
        self.assertContains(valid, 'class="auth-reveal"', count=2)
        self.assertContains(valid, 'name="csrfmiddlewaretoken"')
        self.client.force_login(user)
        change = self.client.get(reverse('password_change'))
        self.assertContains(change, 'class="auth-reveal"', count=3)
        self.assertContains(change, 'name="old_password"')
