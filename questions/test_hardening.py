from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from subjects.forms import TopicForm
from teachers.test_helpers import ExamFixture
from .forms import QuestionForm


class QuestionValidationTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.question = self.items[0].question
        self.data = dict(subject=self.topic.subject_id, topic=self.topic.pk, question_text='Example',
                         option_a='One', option_b='Two', option_c='Three', option_d='Four',
                         correct_option='A', explanation='Explanation', difficulty_level=1)

    def test_option_key_and_distinct_normalized_choices(self):
        self.assertTrue(QuestionForm(self.data).is_valid())
        for value in ('Z', 'a', 'AB', ''):
            self.assertIn('correct_option', QuestionForm({**self.data, 'correct_option': value}).errors)
        for key in ('option_b', 'option_c', 'option_d'):
            self.assertFalse(QuestionForm({**self.data, key: '  ONE '}).is_valid())

    def test_inactive_subject_and_topic_are_not_selectable(self):
        self.topic.is_active = False
        self.topic.save()
        self.assertIn('topic', QuestionForm(self.data).errors)
        self.topic.is_active = True
        self.topic.save()
        self.topic.subject.is_active = False
        self.topic.subject.save()
        self.assertIn('subject', QuestionForm(self.data).errors)
        self.assertIn('subject', TopicForm({'subject': self.topic.subject_id, 'name': 'Topic'}).errors)

    def test_filters_and_api_reject_invalid_integers(self):
        self.client.force_login(self.teacher)
        for bad in ('bad', '-1', '1.5', '0', '9' * 60):
            for key in ('subject', 'topic', 'difficulty'):
                self.assertEqual(self.client.get(reverse('question_list'), {key: bad}).status_code, 400)
            self.assertEqual(self.client.get(reverse('topics_by_subject_api'),
                                            {'subject_id': bad}).status_code, 400)
        self.assertEqual(self.client.get(reverse('topics_by_subject_api')).status_code, 400)

    def test_deletions_require_post_csrf_and_ownership(self):
        admin = User.objects.create_superuser('root')
        client = Client(enforce_csrf_checks=True)
        for route, obj, owner, page in [
            ('delete_question', self.question, self.teacher, 'question_list'),
            ('delete_subject', self.topic.subject, admin, 'subject_list'),
        ]:
            url = reverse(route, args=[obj.pk])
            self.client.force_login(self.student)
            self.assertEqual(self.client.post(url).status_code, 403)
            client.force_login(owner)
            self.assertEqual(client.get(url).status_code, 405)
            self.assertEqual(client.post(url).status_code, 403)
            obj.refresh_from_db()
            self.assertTrue(obj.is_active)
            response = client.get(reverse(page))
            self.assertContains(response, 'csrfmiddlewaretoken')
            token = client.cookies['csrftoken'].value
            self.assertEqual(client.post(url, {'csrfmiddlewaretoken': token}).status_code, 302)
            obj.refresh_from_db()
            self.assertFalse(obj.is_active)

    def test_students_have_no_question_bank_navigation(self):
        self.question.is_global = True
        self.question.save()
        self.client.force_login(self.student)
        for url in (reverse('subject_list'), reverse('question_detail', args=[self.question.pk])):
            self.assertNotContains(self.client.get(url), 'href="' + reverse('question_list'))
