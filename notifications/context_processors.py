from django.utils.functional import SimpleLazyObject


def notifications(request):
    if not request.user.is_authenticated:
        return {}
    unread = request.user.notifications.filter(read_at__isnull=True)
    return {
        'unread_count': SimpleLazyObject(unread.count),
        'unread_preview': unread[:4],
    }
