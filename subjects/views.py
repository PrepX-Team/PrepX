from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from core.validation import integer
from .forms import SubjectForm, TopicForm
from .models import Subject, Topic


@login_required
def subject_list(request):
    manage = request.user.role in ('admin', 'teacher') and not request.user.approval_revoked
    subjects = Subject.objects.all()
    topics = Topic.objects.order_by('name')
    if not manage:
        subjects = subjects.filter(is_active=True)
        topics = topics.filter(is_active=True)
    return render(request, 'subjects/list.html', {
        'subjects': subjects.prefetch_related(Prefetch('topics', queryset=topics)),
        'manage': manage,
    })


def _save_form(request, form, template):
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('subject_list')
    return render(request, template, {'form': form, 'editing': bool(form.instance.pk)})


@role_required('admin', 'teacher')
def add_subject(request, pk=None):
    subject = get_object_or_404(Subject, pk=pk, is_active=True) if pk is not None else None
    form = SubjectForm(request.POST if request.method == 'POST' else None, instance=subject)
    return _save_form(request, form, 'subjects/add_subject.html')


@role_required('admin', 'teacher')
def add_topic(request, pk=None):
    topic = get_object_or_404(
        Topic, pk=pk, is_active=True, subject__is_active=True,
    ) if pk is not None else None
    initial = {'subject': request.GET.get('subject')} if topic is None else {}
    form = TopicForm(request.POST if request.method == 'POST' else None, instance=topic, initial=initial)
    return _save_form(request, form, 'subjects/add_topic.html')


@role_required('admin', 'teacher')
@require_POST
def set_subject_active(request, pk, active):
    # Leave individual topic flags intact so restoring a parent respects earlier decisions.
    subject = get_object_or_404(Subject, pk=pk)
    subject.is_active = active
    subject.save(update_fields=['is_active', 'updated_at'])
    return redirect('subject_list')


@role_required('admin', 'teacher')
@require_POST
def set_topic_active(request, pk, active):
    topic = get_object_or_404(Topic, pk=pk, subject__is_active=True)
    topic.is_active = active
    topic.save(update_fields=['is_active', 'updated_at'])
    return redirect('subject_list')


@login_required
def topics_by_subject_api(request):
    try:
        subject_id = integer(request.GET.get('subject_id'))
    except ValueError:
        return JsonResponse({'error': 'Invalid subject ID.'}, status=400)
    topics = Topic.objects.filter(
        subject_id=subject_id, is_active=True, subject__is_active=True
    ).order_by('name').values('id', 'name')
    return JsonResponse(list(topics), safe=False)
