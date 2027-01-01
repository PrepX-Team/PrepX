from django import forms
from django.db.models import Q

from questions.models import Question
from results.models import Result
from teachers.models import ConductedExam
from .models import Feedback, FeedbackUpdate


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ['category', 'message', 'result', 'exam', 'question']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select'}),
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 5}),
            'result': forms.HiddenInput(), 'exam': forms.HiddenInput(), 'question': forms.HiddenInput(),
        }
        error_messages = {'message': {'required': 'Describe what happened or what you would like to change.'}}

    def __init__(self, *args, student, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.student = student
        self.fields['result'].queryset = Result.objects.filter(student=student).filter(
            Q(practice_attempt__status='submitted') | Q(conducted_participant__exam__status='completed')
        ).select_related('conducted_participant__exam', 'practice_attempt')
        self.fields['exam'].queryset = ConductedExam.objects.filter(
            status='completed', participants__student=student,
            participants__status__in=['submitted', 'auto_submitted'],
        )

    def clean(self):
        data = super().clean()
        result, exam, question = (data.get(key) for key in ('result', 'exam', 'question'))
        if result:
            linked = result.conducted_participant.exam if result.conducted_participant_id else None
            if exam and exam != linked:
                raise forms.ValidationError('The exam does not match your result.')
            exam = data['exam'] = linked
        if question:
            if exam:
                item = exam.exam_questions.filter(question=question).first()
                if not item:
                    raise forms.ValidationError('This question is not part of your exam.')
                self.instance.question_text = item.snapshot['question_text']
            else:
                if result:
                    visible = result.practice_attempt.answers.filter(question=question).exists()
                else:
                    visible = Question.objects.filter(
                        pk=question.pk, is_global=True, status='approved', is_active=True,
                        subject__is_active=True, topic__is_active=True,
                    ).exists()
                if not visible:
                    raise forms.ValidationError('This question is unavailable.')
                self.instance.question_text = question.question_text
        if data.get('category') == Feedback.Category.QUESTION and not question:
            raise forms.ValidationError('Open a question in My results and choose Report question.')
        return data


class ReviewForm(forms.ModelForm):
    class Meta:
        model = FeedbackUpdate
        fields = ['status', 'response']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select'}),
            'response': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }
