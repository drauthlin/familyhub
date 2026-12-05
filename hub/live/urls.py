from django.urls import path

from hub.live import views

app_name = "live"

urlpatterns = [
    path("events", views.events, name="events"),
]
