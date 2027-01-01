"""Keep navigation and current-page semantics identical on mobile and desktop."""
from django.urls import reverse


STUDENT = [
    ('student_dashboard', 'grid-1x2', 'Overview'),
    ('practice_home', 'journal-check', 'Practice tests'),
    ('student_join_exam', 'door-open', 'Join an exam'),
    ('result_list', 'clipboard-data', 'My results'),
    ('student_analytics', 'bar-chart-line', 'Analytics'),
    ('student_recommendations', 'compass', 'Recommendations'),
    ('certificate_list', 'award', 'Certificates'),
]
CATALOG = [
    ('subject_list', 'journal-bookmark', 'Subjects & topics'),
    ('question_list', 'journal-text', 'Question bank'),
]
TEACHER = [
    ('teacher_dashboard', 'grid-1x2', 'Overview'),
    ('teacher_create_exam', 'file-earmark-plus', 'Create exam'),
    ('teacher_exam_list', 'collection', 'Manage exams'),
    ('teacher_previous_conducted_exams', 'clock-history', 'Exam reports'),
    *CATALOG,
    ('add_question', 'plus-circle', 'Add question'),
]
ADMIN = [
    ('admin_dashboard', 'grid-1x2', 'Overview'),
    ('pending_teachers', 'person-check', 'Teacher approvals'),
    *CATALOG,
]


def navigation(request):
    user = request.user
    if not user.is_authenticated:
        return {}
    role = user.role
    links = list({'teacher': TEACHER, 'student': STUDENT, 'admin': ADMIN}.get(role, []))
    links.extend([
        ('feedback_list', 'chat-left-text', 'Feedback'),
        ('notification_list', 'bell', 'Notifications'),
    ])
    if role == 'admin' and user.is_staff:
        links.append(('admin:index', 'gear', 'Django Admin'))
    links.append(('profile', 'person-circle', 'My profile'))
    current = getattr(request.resolver_match, 'url_name', '') or ''
    section = current
    if current.startswith('practice_'):
        section = 'practice_home'
    elif current.startswith('student_exam_') or current == 'student_take_exam':
        section = 'student_join_exam'
    elif current.startswith('teacher_previous_'):
        section = 'teacher_previous_conducted_exams'
    elif current.startswith('teacher_') and current not in ('teacher_dashboard', 'teacher_create_exam'):
        section = 'teacher_exam_list'
    elif current.startswith('feedback_'):
        section = 'feedback_list'
    elif current in ('edit_profile', 'password_change'):
        section = 'profile'
    elif current == 'result_detail':
        section = 'result_list'
    elif current in ('edit_question', 'question_detail') or (current == 'add_question' and role == 'admin'):
        section = 'practice_home' if role == 'student' else 'question_list'
    elif current.endswith(('_subject', '_topic')):
        section = 'subject_list'
    elif current.startswith('certificate_'):
        section = 'certificate_list'
    return {'portal_links': [
        {'url': reverse(route), 'label': label, 'icon': icon, 'active': route == section}
        for route, icon, label in links
    ]}
