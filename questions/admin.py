from django.contrib import admin
from .models import Question
from .forms import QuestionForm


class AdminQuestionForm(QuestionForm):
    class Meta(QuestionForm.Meta):
        fields = '__all__'


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    form = AdminQuestionForm
    list_display = ('question_text_short', 'subject', 'topic', 'difficulty_level', 'is_global', 'status', 'created_by', 'is_active')
    search_fields = ('question_text', 'explanation')
    list_filter = ('subject', 'difficulty_level', 'is_global', 'status', 'is_active')
    ordering = ('-created_at',)

    def question_text_short(self, obj):
        return obj.question_text[:50]
    question_text_short.short_description = 'Question'