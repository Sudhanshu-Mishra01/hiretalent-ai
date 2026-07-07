from django.urls import path
from . import views

app_name = 'hiring'

urlpatterns = [
    path('', views.job_list, name='job_list'),
    path('create/', views.job_create, name='job_create'),
    path('<int:pk>/', views.job_detail, name='job_detail'),
    path('<int:pk>/edit/', views.job_edit, name='job_edit'),
    path('generate-jd/', views.generate_jd_view, name='generate_jd'),
    path('suggest-skills/', views.api_suggest_skills, name='api_suggest_skills'),
    path('parse-resume/', views.api_parse_resume, name='api_parse_resume'),
    path('<int:job_pk>/applications/', views.applications, name='applications'),
    path('<int:job_pk>/applications/upload/', views.upload_application, name='upload_application'),
    path('applications/<int:app_pk>/screen/', views.screen_application, name='screen_application'),
    path('applications/<int:app_pk>/update-status/', views.update_application_status, name='update_application_status'),
    path('applications/<int:app_pk>/delete/', views.delete_application, name='delete_application'),
    # Leads Hub
    path('leads/', views.leads_hub, name='leads_hub'),
    # LinkedIn Lead Extraction
    path('leads/linkedin/', views.linkedin_leads, name='linkedin_leads'),
    path('leads/submit/', views.submit_linkedin_leads, name='submit_linkedin_leads'),
    path('leads/<int:pk>/', views.linkedin_lead_detail, name='linkedin_lead_detail'),
    path('leads/<int:pk>/delete/', views.delete_linkedin_lead, name='delete_linkedin_lead'),
    # Bulk Email
    path('email-templates/', views.email_templates, name='email_templates'),
    path('email-templates/json/', views.get_email_templates_json, name='email_templates_json'),
    path('<int:job_pk>/applications/bulk-email/', views.bulk_email_send, name='bulk_email_send'),
]
