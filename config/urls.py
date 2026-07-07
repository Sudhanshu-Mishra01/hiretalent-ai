from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('apps.accounts.urls', namespace='accounts')),
    path('dashboard/', include('apps.dashboard.urls', namespace='dashboard')),
    path('jobs/', include('apps.hiring.urls', namespace='hiring')),
    path('interviews/', include('apps.interviews.urls', namespace='interviews')),
    path('aptitude/', include('apps.aptitude.urls', namespace='aptitude')),
    path('billing/', include('apps.subscriptions.urls', namespace='subscriptions')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
