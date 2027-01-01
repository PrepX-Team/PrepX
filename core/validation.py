"""Parse untrusted input before passing it to integer fields or JSON handlers."""
import json


def integer(value, *, minimum=1, maximum=2**63 - 1):
    if isinstance(value, str):
        if not (value.isascii() and value.isdecimal() and len(value) <= 19):
            raise ValueError('Invalid integer.')
        value = int(value)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('Integer outside allowed range.')
    return value


def question_filters(params):
    filters = {}
    for key in ('subject', 'topic', 'difficulty'):
        value = params.get(key, '').strip()
        if value:
            field = 'difficulty_level' if key == 'difficulty' else f'{key}_id'
            filters[field] = integer(value, maximum=10 if key == 'difficulty' else 2**63 - 1)
    return filters


def json_object(request):
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError) as exc:
        raise ValueError('Malformed JSON.') from exc
    if not isinstance(payload, dict):
        raise ValueError('Expected a JSON object.')
    return payload
