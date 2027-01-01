from django.contrib import admin
from .models import Certificate


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ('recipient_name', 'topic_name', 'certificate_id', 'completed_at', 'is_revoked')
    list_filter = ('is_revoked',)
    search_fields = ('recipient_name', 'student__username', 'subject_name', 'topic_name', 'certificate_id')
    readonly_fields = ('student', 'topic', 'recipient_name', 'subject_name', 'topic_name',
                       'certificate_id', 'completed_at', 'issued_at', 'revoked_at')

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.is_revoked:
            return self.readonly_fields + ('is_revoked',)
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        # Certificates are issued by the eligibility service only.
        return False
