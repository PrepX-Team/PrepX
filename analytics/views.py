from django.shortcuts import render

from accounts.decorators import role_required
from core.constants import QUESTIONS_PER_TEST

from . import services


@role_required('student')
def student_analytics(request):
    student = request.user
    topics = services.topic_analytics(student)

    return render(
        request,
        'analytics/student.html',
        {
            'overview': services.student_overview(student),
            'score_total': QUESTIONS_PER_TEST,
            'topics': topics,
            'charts': services.practice_charts(student, topics),
            'difficulty': services.difficulty_analytics(student),
            'time': services.time_analytics(student),
            'weak_strong': services.weak_strong_topics(student, topics),
            'trend': services.trend(student),
        },
    )