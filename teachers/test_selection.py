from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from teachers.forms import ConductedExamForm
from teachers.test_helpers import ExamFixture


class DraftSelectionTests(ExamFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.exam.status = 'draft'
        self.exam.save()
        self.client.force_login(self.teacher)
        self.url = reverse('teacher_select_exam_questions', args=[self.exam.pk])
        self.first, self.second = [str(row.question_id) for row in self.items]

    def test_deselection_persists_through_multiple_filters_and_save(self):
        response = self.client.post(self.url, {
            'action': 'filter', 'search': 'question 1', 'questions': [self.second],
            'marks_' + self.second: '2.50',
        })
        self.assertEqual(response.context['hidden_questions'], {self.second: '2.50'})
        self.assertFalse(response.context['questions'][0].is_selected)
        self.assertContains(response, f'name="marks_{self.second}" value="2.50"')
        response = self.client.post(self.url, {
            'action': 'filter', 'questions': [self.second], 'marks_' + self.second: '2.50',
        })
        self.assertEqual(response.context['selected_questions'], {self.second: '2.50'})
        self.assertEqual(self.client.post(self.url, {
            'questions': [self.second], 'marks_' + self.second: '2.50',
        }).status_code, 302)
        only = self.exam.exam_questions.get()
        self.assertEqual(only.question_id, int(self.second))
        self.assertEqual(only.marks, Decimal('2.50'))

    def test_empty_selection_does_not_reload_existing_paper(self):
        self.client.post(self.url, {'action': 'filter', 'search': 'nothing'})
        self.assertEqual(self.client.get(self.url).context['selected_questions'], {})
        self.assertEqual(self.client.post(self.url, {'action': 'filter'}).context['selected_questions'], {})
        self.assertEqual(self.exam.exam_questions.count(), 2)

    def test_invalid_filters_ids_and_marks_leave_paper_unchanged(self):
        for key in ('subject', 'topic', 'difficulty', 'selected_questions'):
            self.assertEqual(self.client.get(self.url, {key: 'bad'}).status_code, 400)
        for value in ('', '0', '-1', '1.001', '10000', 'NaN', 'Infinity', '1e9999999'):
            response = self.client.post(self.url, {'questions': [self.first], 'marks_' + self.first: value})
            self.assertEqual(response.status_code, 400, value)
        self.assertEqual(self.client.post(self.url, {'questions': ['bad']}).status_code, 400)
        self.assertEqual(self.exam.exam_questions.count(), 2)

    def test_unapproved_global_and_inactive_topics_are_blocked_at_save_and_launch(self):
        question = self.items[0].question
        question.is_global = True
        for status in ('pending', 'rejected'):
            question.status = status
            question.save()
            self.assertNotIn(question, self.client.get(self.url).context['questions'])
            self.assertEqual(self.client.post(self.url, {'questions': [self.first]}).status_code, 400)
            self.client.post(reverse('teacher_launch_exam', args=[self.exam.pk]))
            self.exam.refresh_from_db()
            self.assertEqual(self.exam.status, 'draft')
        self.topic.is_active = False
        self.topic.save()
        self.assertEqual(self.client.post(self.url, {'questions': [self.second]}).status_code, 400)

    def test_valid_and_invalid_durations_and_penalties(self):
        data = {'exam_name': 'Test', 'duration_minutes': 1,
                'negative_marking_enabled': True, 'negative_marks': '9999.99'}
        self.assertTrue(ConductedExamForm(data).is_valid())
        for duration in ('', '0', '-1', '0.5', 'invalid', str(2**40)):
            self.assertIn('duration_minutes', ConductedExamForm({**data, 'duration_minutes': duration}).errors)
        for penalty in ('', '-1', '0', '0.001', '10000', 'NaN', 'Infinity'):
            self.assertIn('negative_marks', ConductedExamForm({**data, 'negative_marks': penalty}).errors)
