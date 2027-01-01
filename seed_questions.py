"""Compatibility entry point for the Django seed_questions command."""
import os
import sys


def seed(*args):
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    from django.core.management import call_command
    return call_command('seed_questions', *args)


if __name__ == '__main__':
    from django.core.management import execute_from_command_line
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    execute_from_command_line([sys.argv[0], 'seed_questions', *sys.argv[1:]])
