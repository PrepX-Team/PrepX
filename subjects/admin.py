from django.contrib import admin
from .models import Subject, Topic
from .forms import TopicForm


class AdminTopicForm(TopicForm):
    class Meta(TopicForm.Meta):
        fields = '__all__'


class CatalogAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Subject)
class SubjectAdmin(CatalogAdmin):
    list_display = ('name', 'is_active', 'created_at')
    search_fields = ('name',)
    list_filter = ('is_active',)
    ordering = ('name',)

@admin.register(Topic)
class TopicAdmin(CatalogAdmin):
    form = AdminTopicForm
    list_display = ('name', 'subject', 'is_active', 'created_at')
    search_fields = ('name', 'subject__name')
    list_filter = ('subject', 'is_active')
    ordering = ('subject__name', 'name')