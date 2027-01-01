from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class UniqueEmailMixin:
    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class StudentRegisterForm(UniqueEmailMixin, UserCreationForm):
    email = forms.EmailField(required=True)
    role = 'student'

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'username', 'email', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.role
        user.is_approved = self.role != 'teacher'
        if commit:
            user.save()
        return user


class TeacherRegisterForm(StudentRegisterForm):
    role = 'teacher'


class ProfileEditForm(UniqueEmailMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']
