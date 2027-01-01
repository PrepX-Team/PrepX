from django import forms
from .models import Subject, Topic


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name']


class TopicForm(forms.ModelForm):
    subject = forms.ModelChoiceField(queryset=Subject.objects.filter(is_active=True))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Moving a topic would invalidate existing question/subject pairs.
            self.fields['subject'].disabled = True

    class Meta:
        model = Topic
        fields = ['subject', 'name']