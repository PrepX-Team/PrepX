"""Build a local, self-contained showcase through the normal grading services."""
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from core.constants import QUESTIONS_PER_TEST
from exams.models import ExamAnswer, ExamAttempt
from exams.services.practice import get_eligible_questions
from exams.services.submission import submit_practice_attempt
from feedback.models import Feedback, FeedbackUpdate
from notifications.models import Notification
from notifications.services import notify
from question_bank import GENERATORS, generate_questions
from questions.management.commands.seed_questions import add_missing_questions, catalog_entry
from results.services import finalize_conducted_exam, finish_conducted_exam
from subjects.models import Subject, Topic
from teachers.models import ConductedExam, ConductedExamParticipant, ConductedExamQuestion


DEMO_GROUP = 'PrepX sample workspace v1'
ACCOUNTS = {
    'admin': 'Isha Raman',
    'teacher': 'Arjun Mehta',
    'student': 'Maya Shah',
}
CLASSMATES = (
    'Aditya Rao', 'Zoya Malik', 'Dev Patel', 'Sara Ali', 'Neha Sen',
    'Kiran Das', 'Rohan Bose', 'Anika Roy', 'Aman Jain', 'Nina Kapoor',
    'Jai Kumar', 'Vera Paul', 'Pia Verma', 'Kabir Khan', 'Raj Bhat',
)


def demo_user(group, suffix, name, role, password=None):
    username = f'demo_{suffix}'
    email = f'{username}@example.invalid'
    if User.objects.filter(Q(username__iexact=username) | Q(email__iexact=email)).exists():
        raise CommandError(f'Account collision for {username}. No demo data was written.')
    first, last = name.split()
    user = User.objects.create_user(
        username=username, email=email, first_name=first, last_name=last,
        role=role, is_approved=True, password=password,
    )
    group.user_set.add(user)
    return user


def prepare_pools(author):
    pools = {}
    for subject_name, name in GENERATORS:
        subject = catalog_entry(Subject, subject_name, False)
        topic = catalog_entry(Topic, name, False, subject=subject)
        for level in range(1, 11):
            bank = generate_questions(subject_name, name, level)
            add_missing_questions(topic, level, bank, author)
            if level > 1 and name != 'Average':
                continue
            expected = {row['question_text']: row for row in bank}
            matches = {}
            for question in get_eligible_questions(topic, level).filter(
                question_text__in=expected
            ).order_by('pk'):
                row = expected[question.question_text]
                if all(getattr(question, field) == value for field, value in row.items()):
                    matches[question.question_text] = question
            if len(matches) < QUESTIONS_PER_TEST:
                raise CommandError(f'Insufficient verified questions for {name} level {level}.')
            pools[name, level] = topic, list(matches.values())[:QUESTIONS_PER_TEST]
    return pools


def choice(key, correct):
    return key if correct else ('B' if key == 'A' else 'A')


def practice_journey(student, pools, now):
    # Every advancing Average test reaches the 75% unlock threshold.
    history = [('Average', n, score) for n, score in enumerate(
        (15, 16, 15, 17, 17, 16, 18, 17, 19, 20), 1
    )]
    for index, name, score in (
        (0, 'Ratio & Proportion', 11), (2, 'Profit & Loss', 14),
        (5, 'Blood Relations', 18), (8, 'Coding-Decoding', 13),
        (11, 'Number/Letter Series', 16),
    ):
        history.insert(index, (name, 1, score))
    for i, (name, level, correct) in enumerate(history):
        topic, questions = pools[name, level]
        minutes = 14 + i % 8
        start = now - timedelta(days=len(history) - i, minutes=minutes)
        attempt = ExamAttempt.objects.create(
            student=student, topic=topic, test_number=level, start_time=start, duration=minutes,
        )
        ExamAnswer.objects.bulk_create([
            ExamAnswer(attempt=attempt, question=question, question_order=n,
                       selected_option=choice(question.correct_option, n <= correct),
                       time_spent=minutes * 60 // len(questions))
            for n, question in enumerate(questions, 1)
        ])
        submit_practice_attempt(attempt)


def completed_exam(teacher, students, pools, now):
    start = now - timedelta(minutes=18)
    exam = ConductedExam.objects.create(
        teacher=teacher, exam_name='Quantitative aptitude · Foundation assessment',
        duration_minutes=25, status='ongoing', started_at=start, ends_at=start + timedelta(minutes=25),
        negative_marking_enabled=True, negative_marks=Decimal('0.25'),
    )
    paper = [
        ConductedExamQuestion.objects.create(exam=exam, question=question, marks=1, question_order=n)
        for n, question in enumerate(pools['Ratio & Proportion', 1][1][:10], 1)
    ]
    # Vary the number of correct responses and the order of difficulty.
    correct_counts = (15, 12, 8, 14, 10, 5, 13, 9, 11, 7)
    # A fixed sample keeps reports reproducible while mixing up who misses each item.
    rng = random.Random(42)
    correct_students = []
    for count in correct_counts:
        ranking = sorted(range(len(students)), key=lambda i: i + rng.uniform(-7, 7))
        correct_students.append({students[i] for i in ranking[:count]})
    for student in students:
        participant = ConductedExamParticipant.objects.create(
            exam=exam, student=student, status='ongoing', started_at=start,
        )
        exam.participants.filter(pk=participant.pk).update(joined_at=start - timedelta(minutes=2))
        answers = {
            f'question_{item.pk}': choice(item.snapshot['correct_option'], student in correct_students[j])
            for j, item in enumerate(paper)
        }
        finalize_conducted_exam(exam.pk, student.pk, form=answers)
    # Avoid the publication broadcast to unrelated accounts.
    finish_conducted_exam(exam.pk, teacher.pk)


class Command(BaseCommand):
    help = 'Seed an isolated set of sample users and activity in a development database.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('seed_demo is disabled when DJANGO_DEBUG is false.')
        with transaction.atomic():
            group, created = Group.objects.get_or_create(name=DEMO_GROUP)
            if not created:
                if not all(group.user_set.filter(username=f'demo_{role}', role=role).exists()
                           for role in ACCOUNTS):
                    raise CommandError('Demo marker is incomplete. Use a fresh development database.')
                self.stdout.write('Demo already exists. No records or passwords changed.')
                return

            password = secrets.token_urlsafe(18)
            users = {
                role: demo_user(group, role, name, role, password)
                for role, name in ACCOUNTS.items()
            }
            admin, teacher, student = users['admin'], users['teacher'], users['student']
            classmates = [
                demo_user(group, f'peer_{index:02}', name, 'student')
                for index, name in enumerate(CLASSMATES, 1)
            ]
            pools = prepare_pools(admin)
            now = timezone.now()
            practice_journey(student, pools, now)
            completed_exam(teacher, [student, *classmates], pools, now)
            ConductedExam.objects.create(
                teacher=teacher, exam_name='Reasoning skills · Weekly check-in', duration_minutes=20,
            )
            Feedback.objects.create(
                student=student, category='suggestion',
                message='Could we have more timed sets for ratio and proportion?',
            )
            feedback = Feedback.objects.create(
                student=student, category='general', status='resolved',
                message='Where can I find my certificate after completing all ten levels?',
            )
            FeedbackUpdate.objects.create(
                feedback=feedback, reviewer=teacher, status=feedback.status,
                response='Open Certificates in your sidebar to download your PDF or copy the verification link.',
            )
            notify(student, Notification.Kind.FEEDBACK, 'Your certificate question was resolved.',
                   'feedback_detail', feedback.pk)
            notify(teacher, Notification.Kind.APPROVED, 'Your teacher account is approved.', 'teacher_dashboard')
        self.stdout.write(self.style.SUCCESS('Demo created. Sign in as demo_admin, demo_teacher or demo_student.'))
        self.stdout.write(f'Generated local demo password (shown once): {password}')
