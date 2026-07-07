from django.urls import path
from . import views

app_name = 'aptitude'

urlpatterns = [
    # Recruiter-side
    path('', views.test_list, name='list'),
    path('create/', views.test_create, name='create'),
    path('<int:pk>/', views.test_detail, name='test_detail'),
    path('<int:pk>/edit/', views.test_edit, name='edit'),
    path('<int:pk>/delete/', views.test_delete, name='delete'),
    path('<int:pk>/send/', views.test_send, name='send'),
    path('<int:pk>/save-questions/', views.save_questions, name='save_questions'),

    path('assignments/', views.assignment_list, name='assignment_list'),
    path('assignments/<uuid:pk>/', views.assignment_detail, name='assignment_detail'),
    path('assignments/<uuid:pk>/resend/', views.assignment_resend, name='assignment_resend'),
    path('assignments/<uuid:pk>/cancel/', views.assignment_cancel, name='assignment_cancel'),

    # Candidate-side (public, no auth)
    path('invite/<str:token>/', views.candidate_landing, name='candidate_landing'),
    path('test/<str:token>/', views.test_room, name='room'),
    path('api/<str:token>/answer/', views.api_save_answer, name='api_save_answer'),
    path('api/<str:token>/event/', views.api_record_event, name='api_record_event'),
    path('api/<str:token>/submit/', views.api_submit_test, name='api_submit_test'),
]
