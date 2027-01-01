from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from accounts.models import User
from questions.models import Question
from subjects.models import Subject, Topic
from teachers.models import ConductedExam, ConductedExamQuestion, ConductedExamParticipant


class ExamFixture:
    def setUp(self):
        super().setUp()
        self.teacher = User.objects.create_user(username='educator', role='teacher')
        self.student = User.objects.create_user(username='learner', role='student')
        subject = Subject.objects.create(name='Math')
        self.topic = Topic.objects.create(name='Numbers', subject=subject)
        now = timezone.now()
        self.exam = ConductedExam.objects.create(
            teacher=self.teacher, exam_name='Quiz', duration_minutes=10,
            status='ongoing', started_at=now, ends_at=now + timedelta(minutes=10),
            negative_marking_enabled=True, negative_marks=Decimal('0.50'),
        )
        self.items = []
        for index, marks in enumerate((3, 1), 1):
            question = Question.objects.create(
                subject=subject, topic=self.topic, created_by=self.teacher,
                question_text=f'Original question {index}', explanation=f'Original reason {index}',
                option_a='One', option_b='Two', option_c='Three', option_d='Four',
                correct_option='A', difficulty_level=1, status='approved',
            )
            self.items.append(ConductedExamQuestion.objects.create(
                exam=self.exam, question=question, marks=marks, question_order=index,
            ))
        self.participant = ConductedExamParticipant.objects.create(
            exam=self.exam, student=self.student, status='ongoing', started_at=now,
        )
        self.form = {f'question_{self.items[0].pk}': 'A', f'question_{self.items[1].pk}': 'B'}

    def expire(self):
        self.exam.ends_at = timezone.now() - timedelta(minutes=5)
        self.exam.started_at = self.exam.ends_at - timedelta(minutes=10)
        self.exam.save()
        self.participant.started_at = self.exam.started_at
        self.participant.save(update_fields=['started_at'])
