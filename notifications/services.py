"""Write in-app notices in the transaction that changes the originating record."""
from django.urls import reverse

from accounts.models import User
from .models import Notification


def notify(recipient, kind, message, view=None, *args):
    return Notification.objects.create(
        recipient=recipient, kind=kind, message=message,
        link=reverse(view, args=args) if view else '',
    )


def exam_published(exam):
    # Exams are key-gated. Announce availability without distributing the key.
    recipients = User.objects.filter(role='student', is_active=True).values_list('pk', flat=True)
    join_url = reverse('student_join_exam')
    Notification.objects.bulk_create([
        Notification(recipient_id=pk, kind=Notification.Kind.PUBLISHED,
                     message=f'{exam.exam_name} is open. Use the key from your teacher to join.',
                     link=join_url)
        for pk in recipients
    ], batch_size=500)
    notify(exam.teacher, Notification.Kind.PUBLISHED, f'{exam.exam_name} is waiting for students.',
           'teacher_exam_monitor', exam.pk)


def results_released(exam):
    participants = exam.participants.filter(
        status__in=['submitted', 'auto_submitted'], result__isnull=False,
    ).values_list('student_id', 'result__id')
    Notification.objects.bulk_create([
        Notification(recipient_id=student_id, kind=Notification.Kind.RESULTS,
                     message=f'Your result and answer review for {exam.exam_name} are ready.',
                     link=reverse('result_detail', args=[result_id]))
        for student_id, result_id in participants
    ], batch_size=500)
