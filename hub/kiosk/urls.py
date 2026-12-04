from django.urls import path

from hub.kiosk import views

app_name = "kiosk"

urlpatterns = [
    path("", views.family_view, name="family"),
    path("kiosk/agenda", views.agenda_partial, name="agenda"),
    path("kiosk/weather", views.weather_partial, name="weather"),
]
