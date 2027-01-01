"""Serialize exam state transitions before reading participant or answer state."""

from functools import wraps
from time import sleep

from django.db import OperationalError, connection, transaction
from django.db.models import F


def lock_row(queryset, field):
    """Call inside an atomic block. Reserve SQLite's writer before reading."""
    if connection.vendor == 'sqlite':
        queryset.update(**{field: F(field)})
    return queryset.select_for_update().get()


def exam_transaction(operation):
    @wraps(operation)
    def run(*args, **kwargs):
        # Shared-cache SQLite (including Django's test DB) can return LOCKED
        # immediately, bypassing its normal busy timeout. Retry the whole unit.
        outer = connection.in_atomic_block
        for attempt in range(7):
            try:
                with transaction.atomic():
                    return operation(*args, **kwargs)
            except OperationalError as exc:
                if (outer or connection.vendor != 'sqlite' or attempt == 6
                        or 'locked' not in str(exc).lower()):
                    raise
                sleep(0.01 * 2 ** attempt)
    return run
