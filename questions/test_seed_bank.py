"""Validate both the structure and computed keys of the generated bank."""
import re
from fractions import Fraction
from io import StringIO
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from accounts.models import User
from certificates.models import Certificate
from exams.models import ExamAnswer
from exams.services.practice import start_practice_attempt
from exams.services.submission import submit_practice_attempt
from questions.models import Question
from subjects.models import Subject, Topic
from question_bank import GENERATORS, generate_questions


class QuestionBankTests(SimpleTestCase):
    def test_every_topic_has_ten_levels_of_25_valid_distinct_mcqs(self):
        for subject, topic in GENERATORS:
            for level in range(1, 11):
                with self.subTest(subject=subject, topic=topic, level=level):
                    questions = generate_questions(subject, topic, level)
                    self.assertEqual(len(questions), 25)
                    self.assertEqual(len({q['question_text'] for q in questions}), 25)
                    for question in questions:
                        self.assertIn(question['correct_option'], 'ABCD')
                        options = [question[f'option_{letter}'] for letter in 'abcd']
                        self.assertEqual(len(set(options)), 4)
                        self.assertTrue(question['explanation'])

    def test_all_removal_questions_match_the_remaining_sum(self):
        checked = 0
        for level in range(1, 11):
            for row in generate_questions('QA', 'Average', level):
                text = row['question_text']
                if 'removed' not in text:
                    continue
                n, average, removed, remaining = map(int, re.findall(r'\d+', text))
                self.assertEqual(remaining, n - 1)
                expected = Fraction(n * average - removed, remaining)
                answer = row['option_' + row['correct_option'].lower()]
                self.assertEqual(Fraction(answer), expected, text)
                checked += 1
        self.assertEqual(checked, 50)

    def test_letter_sequences_and_options_are_in_the_alphabet(self):
        checked = 0
        for level in range(1, 11):
            for row in generate_questions('LR', 'Number/Letter Series', level):
                text = row['question_text']
                if 'next letter' not in text:
                    continue
                terms = text.split(': ')[1].split(', ')[:-1]
                self.assertEqual(len(terms), 5)
                for value in terms + [row['option_' + key] for key in 'abcd']:
                    self.assertRegex(value, '^[A-Z]$')
                steps = [ord(b) - ord(a) for a, b in zip(terms, terms[1:])]
                self.assertEqual(len(set(steps)), 1)
                expected = chr(ord(terms[-1]) + steps[0])
                self.assertEqual(row['option_' + row['correct_option'].lower()], expected)
                checked += 1
        self.assertEqual(checked, 50)

    def test_all_generated_answer_keys(self):
        # Solve independently from the displayed quantities, in generator template order.
        checked = 0
        for subject, topic in GENERATORS:
            for level in range(1, 11):
                for index, row in enumerate(generate_questions(subject, topic, level)):
                    text = row['question_text']
                    kind = index // 5
                    numbers = [int(x) for x in re.findall(r'\d+', text)]
                    answer = row['option_' + row['correct_option'].lower()]
                    if topic == 'Average':
                        n, mean, *extra = numbers
                        if kind == 0:
                            expected = n * mean
                        elif kind == 1:
                            expected = Fraction(n * mean + extra[0], n + 1)
                        elif kind == 2:
                            expected = Fraction(n * mean - extra[0], n - 1)
                        elif kind == 3:
                            expected = mean + extra[0]
                        else:
                            expected = n * mean - extra[0] * extra[1]
                    elif topic == 'Profit & Loss':
                        price, value = numbers
                        expected = (
                            Fraction(price * (100 + value), 100),
                            Fraction(price * (100 - value), 100),
                            Fraction(100 * (value - price), price),
                            Fraction(price * 100, 100 + value),
                            Fraction(price * (100 - value), 100),
                        )[kind]
                    elif topic == 'Ratio & Proportion':
                        a, b, *other = numbers
                        if kind in (0, 1, 4):
                            expected = Fraction(other[0] * {0: a, 1: b, 4: b - a}[kind], a + b)
                        elif kind == 2:
                            expected = Fraction(other[0] * b, a)
                        else:
                            expected = Fraction(other[-1] * b * other[1], a * other[0])
                    elif topic == 'Number/Letter Series':
                        if kind == 4:
                            letters = text.split(': ')[1].split(', ')[:-1]
                            expected = chr(2 * ord(letters[-1]) - ord(letters[-2]))
                        elif kind == 2:
                            expected = Fraction(numbers[-1] ** 2, numbers[-2])
                        else:
                            a, b, c = numbers[-3:]
                            expected = c + (c - b) + (c - 2 * b + a)
                    elif topic == 'Blood Relations':
                        expected = ('Grandmother', 'Maternal uncle', 'Paternal aunt',
                                    'Maternal grandfather', 'Niece')[kind]
                    else:
                        word = re.search(r'\b[A-Z]{5}\b', text).group()
                        if kind == 3:
                            expected = '-'.join(str(ord(ch) - 64) for ch in word)
                        else:
                            alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
                            if kind in (2, 4):
                                word = word[::-1]
                            shift = 0 if kind == 2 else numbers[0] * (-1 if kind == 1 else 1)
                            expected = ''.join(alphabet[(alphabet.index(ch) + shift) % 26] for ch in word)
                    self.assertEqual(answer, str(expected), text)
                    checked += 1
        self.assertEqual(checked, 1500)


class SeedCommandTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('operator')

    def seed(self, *args):
        call_command('seed_questions', *args, stdout=StringIO())

    def test_clean_catalog_and_idempotent_full_certificate_journey(self):
        Subject.objects.create(name='qa')
        self.seed('--dry-run')
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Topic.objects.exists())
        self.seed()
        self.seed('--check')
        self.seed()
        self.assertEqual(Question.objects.count(), 1500)
        self.assertEqual(Subject.objects.count(), 2)
        self.assertEqual(Topic.objects.count(), 6)
        topic = Topic.objects.get(name='Average')
        student = User.objects.create_user('learner')
        for level in range(1, 11):
            self.assertFalse(Certificate.objects.exists())
            attempt = start_practice_attempt(student, topic, level)
            answers = list(attempt.answers.select_related('question'))
            self.assertEqual(len(answers), 20)
            for answer in answers[:15]:
                answer.selected_option = answer.question.correct_option
            ExamAnswer.objects.bulk_update(answers, ['selected_option'])
            self.assertEqual(submit_practice_attempt(attempt).accuracy, 75)
        self.assertEqual(student.results.count(), 10)
        self.assertEqual(student.certificates.get().topic_name, 'Average')

    def test_invalid_rows_do_not_count_and_are_not_overwritten(self):
        self.seed()
        rows = Question.objects.filter(topic__name='Average', difficulty_level=1)
        ids = list(rows.values_list('pk', flat=True)[:6])
        rows.filter(pk__in=ids).update(correct_option='X')
        with self.assertRaises(CommandError):
            self.seed('--check')
        with self.assertRaises(CommandError):
            self.seed()
        self.assertEqual(rows.filter(correct_option='X').count(), 6)

    def test_inactive_catalog_rolls_back(self):
        Subject.objects.create(name='LR', is_active=False)
        with self.assertRaises(CommandError):
            self.seed()
        self.assertFalse(Subject.objects.filter(name='QA').exists())
        self.assertFalse(Question.objects.exists())
