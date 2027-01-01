import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from subjects.models import Topic


class Certificate(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='certificates')
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name='certificates')
    certificate_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    issued_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField()

    recipient_name = models.CharField(max_length=301, editable=False)
    subject_name = models.CharField(max_length=100, editable=False)
    topic_name = models.CharField(max_length=100, editable=False)
    is_revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True, editable=False)
    revocation_reason = models.TextField(blank=True, help_text='Internal note, hidden from public verification.')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'topic'], name='one_certificate_per_student_topic')]
        ordering = ['-issued_at']

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding:
            self.recipient_name = self.student.get_full_name().strip() or self.student.username
            self.subject_name = self.topic.subject.name
            self.topic_name = self.topic.name
        else:
            original = type(self).objects.select_for_update().get(pk=self.pk)
            immutable = ('certificate_id', 'student_id', 'topic_id', 'recipient_name',
                         'topic_name', 'subject_name', 'issued_at', 'completed_at')
            if any(getattr(self, field) != getattr(original, field) for field in immutable):
                raise ValidationError('Issued certificate details cannot be changed.')
            if original.is_revoked and not self.is_revoked:
                raise ValidationError('A revoked certificate cannot be reactivated.')
            self.revoked_at = original.revoked_at

        if self.is_revoked:
            self.revoked_at = self.revoked_at or timezone.now()
        else:
            self.revoked_at = None
        if kwargs.get('update_fields') is not None and 'is_revoked' in kwargs['update_fields']:
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'revoked_at'}
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.recipient_name} - {self.topic_name}'
