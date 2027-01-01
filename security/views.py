from django.db.models import F
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from core.locking import exam_transaction
from core.validation import json_object
from exams.models import ExamAttempt
from exams.services.submission import locked_attempt
from exams.services.timer import is_editable
from teachers.locking import locked_exam
from teachers.models import ConductedExam, ConductedExamParticipant

from .models import ConductedExamSecurityLog, ExamLog


def _error(message, status):
    return JsonResponse({'success': False, 'error': message}, status=status)


@role_required('student')
@require_POST
@exam_transaction
def log_security_event(request, attempt_id):
    try:
        attempt = locked_attempt(attempt_id, student=request.user, exam__isnull=True)
    except ExamAttempt.DoesNotExist:
        return _error('Attempt not found.', 403)
    if not is_editable(attempt):
        return _error('Attempt closed.', 409)
    try:
        event_type = json_object(request).get('event_type')
    except ValueError:
        return _error('Invalid request.', 400)
    if not isinstance(event_type, str) or event_type not in ExamLog.EventType.values:
        return _error('Invalid event type.', 400)
    ExamLog.objects.create(attempt=attempt, event_type=event_type)
    return JsonResponse({'success': True})


@role_required('student')
@require_POST
@exam_transaction
def log_exam_security_event(request, exam_id):
    try:
        exam = locked_exam(pk=exam_id)
        participant = exam.participants.select_for_update().get(student=request.user)
    except (ConductedExam.DoesNotExist, ConductedExamParticipant.DoesNotExist):
        return _error('Exam is not active.', 403)
    if (participant.status != 'ongoing' or exam.status != 'ongoing' or
            not exam.ends_at or timezone.now() >= exam.ends_at):
        return _error('Exam closed.', 409)

    event_type = request.POST.get('event_type', '').strip()
    if event_type not in ConductedExamSecurityLog.EventType.values:
        return _error('Invalid security event.', 400)
    ConductedExamSecurityLog.objects.create(participant=participant, event_type=event_type)
    exam.participants.filter(pk=participant.pk).update(violation_count=F('violation_count') + 1)
    return JsonResponse({'success': True, 'event_type': event_type})
