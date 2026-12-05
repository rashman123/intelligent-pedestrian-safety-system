from django.contrib import admin
from django.urls import path
from dashboard import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.index),
    path("video/", views.video_feed),
    path("api/live/", views.live_data),
]
