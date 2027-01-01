from django.conf import settings
from django.db import models


class Feedback(models.Model):
    class Category(models.TextChoices):
        GENERAL = 'general', 'General feedback'
        QUESTION = 'question', 'Question issue'
        EXAM = 'exam', 'Exam issue'
        TECHNICAL = 'technical', 'Technical problem'
        SUGGESTION = 'suggestion', 'Suggestion'

    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        IN_REVIEW = 'in_review', 'In review'
        RESOLVED = 'resolved', 'Resolved'
        DISMISSED = 'dismissed', 'Dismissed'

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='feedback_reports')
    category = models.CharField(max_length=20, choices=Category.choices)
    message = models.TextField(max_length=4000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    question = models.ForeignKey('questions.Question', on_delete=models.PROTECT, null=True, blank=True)
    question_text = models.TextField(blank=True)
    exam = models.ForeignKey('teachers.ConductedExam', on_delete=models.PROTECT, null=True, blank=True)
    result = models.ForeignKey('results.Result', on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def visible_to(cls, user):
        reports = cls.objects.all()
        if user.role == 'admin':
            return reports
        if user.role == 'teacher':
            return reports.filter(models.Q(exam__isnull=True) | models.Q(exam__teacher=user))
        return reports.filter(student=user)

    class Meta:
        ordering = ['-updated_at', '-pk']


class FeedbackUpdate(models.Model):
    feedback = models.ForeignKey(Feedback, related_name='updates', on_delete=models.CASCADE)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=Feedback.Status.choices)
    response = models.TextField(max_length=4000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']
