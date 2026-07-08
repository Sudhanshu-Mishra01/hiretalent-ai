from django.urls import path
from . import views

app_name = 'interviews'

urlpatterns = [
    path('', views.interview_list, name='list'),
    path('compare/', views.compare_interviews, name='compare'),
    path('schedule/<int:job_pk>/', views.schedule_interview, name='schedule'),
    path('<uuid:pk>/', views.interview_detail, name='detail'),
    path('<uuid:pk>/decide/', views.submit_decision, name='submit_decision'),
    path('<uuid:pk>/cancel/', views.cancel_interview, name='cancel'),
    path('<uuid:pk>/resend/', views.resend_invite, name='resend_invite'),
    path('<uuid:pk>/regenerate-questions/', views.regenerate_questions, name='regenerate_questions'),
    # Public candidate-facing routes — no auth required
    path('invite/<str:token>/', views.candidate_landing, name='candidate_landing'),
    path('room/<str:token>/', views.interview_room, name='room'),
    path('api/<str:token>/event/', views.record_cheating_event, name='record_event'),
    path('api/<str:token>/answer/', views.submit_answer, name='submit_answer'),
    path('api/<str:token>/complete/', views.complete_interview, name='complete_interview'),
]
