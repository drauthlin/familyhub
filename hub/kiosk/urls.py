from django.urls import path

from hub.kiosk import pager, views
from hub.themes import views as theme_views

app_name = "kiosk"

urlpatterns = [
    path("", pager.pager_view, name="family"),
    path("me", views.person_view, name="person"),
    path("me/event", views.add_event_view, name="add_event"),
    path("me/theme", theme_views.person_theme, name="person_theme"),
    path("week", views.week_view, name="week"),
    path("kiosk/week", views.week_partial, name="week_grid"),
    path("kiosk/agenda", views.agenda_partial, name="agenda"),
    path("kiosk/weather", views.weather_partial, name="weather"),
    path("kiosk/people", views.people_row_partial, name="people_row"),
    path("kiosk/panel/<slug:name>", pager.panel_view, name="panel"),
    path("kiosk/theme", theme_views.theme_state, name="theme"),
    path("kiosk/pin/<slug:slug>", views.pin_view, name="pin"),
    path("kiosk/enroll", views.enroll_view, name="enroll"),
    path("kiosk/unenroll", views.unenroll_view, name="unenroll"),
]
