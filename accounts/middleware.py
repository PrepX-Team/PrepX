from django.contrib.auth import logout
from django.core.exceptions import PermissionDenied


class TeacherApprovalMiddleware:
    """End revoked sessions, including access to shared views and Django admin."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.user.is_authenticated and request.user.approval_revoked:
            logout(request)
            if request.resolver_match.url_name not in {
                'login', 'logout', 'register_student', 'register_teacher',
                'password_reset', 'password_reset_done', 'password_reset_confirm',
                'password_reset_complete', 'certificate_verify',
            }:
                raise PermissionDenied
