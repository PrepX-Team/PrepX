from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST


@login_required
def inbox(request):
    items = request.user.notifications.all()
    unread_only = request.GET.get('filter') == 'unread'
    if unread_only:
        items = items.filter(read_at__isnull=True)
    return render(request, 'notifications/inbox.html', {
        'page_obj': Paginator(items, 15).get_page(request.GET.get('page')),
        'unread_only': unread_only,
    })


@login_required
@require_POST
def mark_read(request, pk):
    item = get_object_or_404(request.user.notifications, pk=pk)
    request.user.notifications.filter(pk=pk, read_at__isnull=True).update(read_at=timezone.now())
    if request.POST.get('open') and item.link:
        return redirect(item.link)
    return redirect('notification_list')


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    return redirect('notification_list')
