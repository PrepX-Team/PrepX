from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.views.decorators.http import require_POST
from core.validation import question_filters
from accounts.decorators import role_required
from .models import Question
from .forms import QuestionForm
from subjects.models import Subject


@role_required('admin', 'teacher')
def add_question(request):
    form = QuestionForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        question = form.save(commit=False)

        question.created_by = request.user

        if request.user.role == 'admin':
            question.is_global = True
            question.status = 'approved'

        elif request.user.role == 'teacher':
            question.is_global = False
            question.status = 'approved'

        question.save()

        return redirect('question_list')

    return render(request, 'questions/add_question.html', {'form': form})


@role_required('admin', 'teacher')
def question_list(request):
    user = request.user

    if user.role == 'admin':
        qs = Question.objects.filter(is_active=True, subject__is_active=True, topic__is_active=True)
    else:
        qs = Question.available_to_teacher(user)

    qs = qs.select_related('subject', 'topic', 'created_by')

    search = request.GET.get('search', '').strip()
    subject_id = request.GET.get('subject', '').strip()
    topic_id = request.GET.get('topic', '').strip()
    difficulty = request.GET.get('difficulty', '').strip()

    if search:
        qs = qs.filter(
            Q(question_text__icontains=search) |
            Q(explanation__icontains=search)
        )

    try:
        qs = qs.filter(**question_filters(request.GET))
    except ValueError:
        return HttpResponseBadRequest('Invalid question filter.')

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    context = {
        'page_obj': page_obj,
        'subjects': Subject.objects.filter(is_active=True),
        'difficulty_range': range(1, 11),
        'search': search,
        'selected_subject': subject_id,
        'selected_topic': topic_id,
        'selected_difficulty': difficulty,
    }

    return render(request, 'questions/list.html', context)


@role_required('admin', 'teacher')
def edit_question(request, pk):
    question = get_object_or_404(Question, pk=pk)

    if request.user.role == 'teacher' and question.created_by_id != request.user.id:
        return HttpResponseForbidden("You cannot edit another teacher's question.")

    form = QuestionForm(request.POST or None, instance=question)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('question_list')

    return render(request, 'questions/add_question.html', {'form': form, 'editing': True})


@role_required('admin', 'teacher')
@require_POST
def delete_question(request, pk):
    question = get_object_or_404(Question, pk=pk)

    if request.user.role == 'teacher' and question.created_by_id != request.user.id:
        return HttpResponseForbidden("You cannot delete another teacher's question.")

    question.is_active = False
    question.save()
    return redirect('question_list')

@role_required('admin', 'teacher', 'student')
def question_detail(request, pk):
    question = get_object_or_404(Question, pk=pk, is_active=True, subject__is_active=True, topic__is_active=True)
    user = request.user

    # Enforce the same visibility rule as the list view, at the object level too
    is_visible = (
        user.role == 'admin'
        or (user.role == 'teacher' and ((question.is_global and question.status == 'approved') or
                                        (not question.is_global and question.created_by_id == user.id)))
        or (user.role == 'student' and question.is_global and question.status == 'approved')
    )
    if not is_visible:
        return HttpResponseForbidden("You cannot access this question.")

    # Students never see the correct answer or explanation through the bank
    show_answer = user.role in ('admin', 'teacher')

    return render(request, 'questions/detail.html', {
        'question': question,
        'show_answer': show_answer,
    })