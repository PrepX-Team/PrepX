from django.urls import path
from . import views

urlpatterns = [
    path('', views.feedback_list, name='feedback_list'),
    path('new/', views.submit, name='feedback_submit'),
    path('<int:pk>/', views.detail, name='feedback_detail'),
]
