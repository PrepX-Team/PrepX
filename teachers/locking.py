from core.locking import lock_row
from .models import ConductedExam


def locked_exam(**filters):
    return lock_row(ConductedExam.objects.filter(**filters), 'status')
