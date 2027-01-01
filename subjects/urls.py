from django.urls import path
from . import views

urlpatterns = [
    path('', views.subject_list, name='subject_list'),
    path('add/', views.add_subject, name='add_subject'),
    path('<int:pk>/edit/', views.add_subject, name='edit_subject'),
    path('<int:pk>/delete/', views.set_subject_active, {'active': False}, name='delete_subject'),
    path('<int:pk>/restore/', views.set_subject_active, {'active': True}, name='restore_subject'),
    path('topic/add/', views.add_topic, name='add_topic'),
    path('topic/<int:pk>/edit/', views.add_topic, name='edit_topic'),
    path('topic/<int:pk>/deactivate/', views.set_topic_active, {'active': False}, name='deactivate_topic'),
    path('topic/<int:pk>/restore/', views.set_topic_active, {'active': True}, name='restore_topic'),
    path('api/topics/', views.topics_by_subject_api, name='topics_by_subject_api'),
]
