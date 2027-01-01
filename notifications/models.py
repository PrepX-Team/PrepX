from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        APPROVED = 'approved', 'Teacher approved'
        REJECTED = 'rejected', 'Teacher application declined'
        PUBLISHED = 'published', 'Exam published'
        RESULTS = 'results', 'Results released'
        CERTIFICATE = 'certificate', 'Certificate earned'
        FEEDBACK = 'feedback', 'Feedback reviewed'

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='notifications')
    kind = models.CharField(max_length=20, choices=Kind.choices)
    message = models.TextField()
    link = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['recipient', 'read_at'])]
