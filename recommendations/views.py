from django.shortcuts import render

from accounts.decorators import role_required
from core.constants import UNLOCK_PERCENTAGE
from .services import get_recommendations


@role_required('student')
def recommendations(request):
    return render(request, 'recommendations/list.html', {
        'recommendations': get_recommendations(request.user),
        'threshold': UNLOCK_PERCENTAGE,
    })
