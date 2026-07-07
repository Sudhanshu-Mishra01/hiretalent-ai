from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.landing, name='landing'),
    path('auth/register/', views.register, name='register'),
    path('auth/login/', views.login_view, name='login'),
    path('auth/logout/', views.logout_view, name='logout'),
    path('team/', views.team, name='team'),
    path('team/<int:pk>/edit/', views.team_member_edit, name='team_member_edit'),
    path('team/<int:pk>/delete/', views.team_member_delete, name='team_member_delete'),
    path('team/<int:pk>/toggle-perm/<str:perm>/', views.team_member_toggle_perm, name='team_member_toggle_perm'),
]
