from django.core.management.base import BaseCommand
from django.db import transaction

from exams.models import ExamAttempt
from results.services import (
    FINAL_STATUSES, get_or_create_conducted_result, get_or_create_practice_result,
)
from teachers.models import ConductedExamParticipant


class Command(BaseCommand):
    help = 'Link missing finalized practice and conducted results without regrading.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Count eligible rows only.')

    @transaction.atomic
    def handle(self, *args, **options):
        practice = ExamAttempt.objects.filter(
            status='submitted', exam__isnull=True, topic__isnull=False,
            test_number__isnull=False, end_time__isnull=False, result__isnull=True,
        )
        conducted = ConductedExamParticipant.objects.filter(
            status__in=FINAL_STATUSES, submitted_at__isnull=False, result__isnull=True,
        )
        self.stdout.write(f'Missing results: practice={practice.count()}, conducted={conducted.count()}')
        if options['dry_run']:
            return
        for source, link in ((practice, get_or_create_practice_result),
                             (conducted, get_or_create_conducted_result)):
            for record in source.select_related('student').order_by('pk').iterator():
                link(record)
