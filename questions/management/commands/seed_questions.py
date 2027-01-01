from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.constants import MAX_TEST_NUMBER, MIN_TEST_NUMBER, QUESTIONS_PER_TEST
from exams.services.practice import get_eligible_questions
from question_bank import TOPICS, generate_questions
from questions.models import Question
from subjects.models import Subject, Topic


def catalog_entry(model, name, check, **scope):
    entries = model.objects.filter(**scope)
    if check:
        entry = entries.filter(name__iexact=name).first()
        if not entry:
            raise CommandError(f'Missing {model.__name__}: {name}')
    else:
        entry, _ = entries.get_or_create(name__iexact=name, defaults={'name': name, **scope})
    if not entry.is_active:
        raise CommandError(f'{entry} is inactive. Restore it in the catalog before seeding.')
    return entry


def add_missing_questions(topic, level, bank, author):
    existing = set(Question.objects.filter(
        topic=topic, difficulty_level=level,
    ).values_list('question_text', flat=True))
    additions = [
        Question(subject=topic.subject, topic=topic, difficulty_level=level,
                 created_by=author, is_global=True, status='approved', **data)
        for data in bank if data['question_text'] not in existing
    ]
    Question.objects.bulk_create(additions)
    return len(additions)


def verified_count(topic, level, bank):
    # Match all generated fields, including the answer key and explanation.
    # Unrelated, private or edited questions must not mask a gap in coverage.
    expected = {row['question_text']: row for row in bank}
    rows = get_eligible_questions(topic, level).filter(
        question_text__in=expected
    ).values(*bank[0].keys())
    return len({row['question_text'] for row in rows if row == expected[row['question_text']]})


class Command(BaseCommand):
    help = 'Add missing generated questions and verify each active practice pool.'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--check', action='store_true', help='Check coverage without writing.')
        mode.add_argument('--dry-run', action='store_true', help='Trial the import and roll it back.')

    @transaction.atomic
    def handle(self, *args, **options):
        check = options['check']
        if not check:
            admin = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by('pk').first()
            if not admin:
                raise CommandError('Create an active superuser with python manage.py createsuperuser first.')

        created = 0
        counts = []
        missing = []
        for subject_name, topic_names in TOPICS.items():
            subject = catalog_entry(Subject, subject_name, check)
            for name in topic_names:
                topic = catalog_entry(Topic, name, check, subject=subject)
                for level in range(MIN_TEST_NUMBER, MAX_TEST_NUMBER + 1):
                    bank = generate_questions(subject_name, name, level)
                    if not check:
                        created += add_missing_questions(topic, level, bank, admin)

                    count = verified_count(topic, level, bank)
                    counts.append(count)
                    if options['verbosity'] > 1:
                        self.stdout.write(f'{topic} / Test {level}: {count} verified')
                    if count < QUESTIONS_PER_TEST:
                        missing.append(f'{topic} / Test {level} ({count})')

        if missing:
            raise CommandError(f'Fewer than {QUESTIONS_PER_TEST} verified questions: ' + ', '.join(missing))
        if options['dry_run']:
            transaction.set_rollback(True)
        summary = 'Dry run, rolled back' if options['dry_run'] else 'Verified'
        self.stdout.write(self.style.SUCCESS(
            f'{summary}: {len(counts)} levels, {sum(counts)} verified questions, '
            f'minimum {min(counts)} per level, {created} added.'
        ))
