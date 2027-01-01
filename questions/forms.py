from django import forms
from .models import Question


class QuestionForm(forms.ModelForm):
    correct_option = forms.ChoiceField(choices=[(key, key) for key in 'ABCD'])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        subject = self.fields['subject']
        topic = self.fields['topic']
        subject.queryset = subject.queryset.filter(is_active=True)
        topic.queryset = topic.queryset.filter(is_active=True, subject__is_active=True)


    class Meta:
        model = Question
        fields = [
            'subject',
            'topic',
            'question_text',
            'option_a',
            'option_b',
            'option_c',
            'option_d',
            'correct_option',
            'explanation',
            'difficulty_level',
        ]

        widgets = {
            'difficulty_level': forms.NumberInput(
                attrs={
                    'min': 1,
                    'max': 10,
                    'step': 1,
                }
            ),
        }

    def clean_difficulty_level(self):
        level = self.cleaned_data['difficulty_level']

        if level < 1 or level > 10:
            raise forms.ValidationError(
                'Difficulty level must be between 1 and 10.'
            )

        return level

    def clean(self):
        cleaned_data = super().clean()

        subject = cleaned_data.get('subject')
        topic = cleaned_data.get('topic')

        if subject and topic and topic.subject_id != subject.id:
            raise forms.ValidationError(
                "The selected topic does not belong to the selected subject."
            )

        options = [cleaned_data.get('option_' + letter) for letter in 'abcd']
        if all(options) and len({' '.join(text.split()).casefold() for text in options}) != 4:
            raise forms.ValidationError('All four answer options must be distinct.')
        return cleaned_data