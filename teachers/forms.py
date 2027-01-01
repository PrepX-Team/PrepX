from decimal import Decimal

from django import forms

from core.validation import integer

from .models import ConductedExam


class ConductedExamForm(forms.ModelForm):

    negative_marks = forms.DecimalField(
        required=False,
        min_value=0,
        max_value=Decimal("9999.99"),
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0',
            'step': '0.01',
            'placeholder': 'Example: 0.50',
        }),
    )

    class Meta:
        model = ConductedExam
        fields = [
            'exam_name',
            'duration_minutes',
            'negative_marking_enabled',
            'negative_marks',
        ]

        widgets = {
            'exam_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter exam name',
            }),

            'duration_minutes': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'placeholder': 'Duration in minutes',
            }),

            'negative_marking_enabled': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
        }

    def clean_duration_minutes(self):
        minutes = self.cleaned_data['duration_minutes']
        if not 1 <= minutes <= 2**31 - 1:
            raise forms.ValidationError('Enter a positive duration within the supported integer range.')
        return minutes

    def clean(self):
        cleaned_data = super().clean()

        negative_enabled = cleaned_data.get(
            'negative_marking_enabled'
        )

        negative_marks = cleaned_data.get(
            'negative_marks'
        )

        if negative_enabled:

            if negative_marks is None or negative_marks <= 0:
                self.add_error(
                    'negative_marks',
                    'Enter negative marks greater than 0.'
                )

        else:
            cleaned_data['negative_marks'] = 0

        return cleaned_data


def parse_selection(data, *, carried=False):
    ids = data.getlist('selected_questions' if carried else 'questions')
    prefix = 'selected_marks_' if carried else 'marks_'
    marks_field = forms.DecimalField(
        min_value=Decimal('0.01'), max_value=Decimal('9999.99'), max_digits=6, decimal_places=2,
    )
    selected = {}
    for raw_id in ids:
        question_id = str(integer(raw_id))
        if question_id in selected:
            raise ValueError('Duplicate question.')
        value = data.get(prefix + raw_id, '1')
        if len(value) > 32:
            raise ValueError('Invalid marks.')
        selected[question_id] = str(marks_field.clean(value))
    return selected
