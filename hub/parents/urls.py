from django.urls import path

from hub.parents import views

app_name = "parents"

urlpatterns = [
    path("", views.home, name="home"),
    path("chores", views.chores, name="chores"),
    path("chores/new", views.chore_edit, name="chore_new"),
    path("chores/<int:chore_id>", views.chore_edit, name="chore_edit"),
    path("chores/<int:chore_id>/toggle", views.chore_toggle, name="chore_toggle"),
    path("people", views.people, name="people"),
    path("people/<slug:slug>/pin", views.set_pin, name="set_pin"),
    path("people/<slug:slug>/unlock", views.unlock, name="unlock"),
    path("people/<slug:slug>/theme-lock", views.theme_lock, name="theme_lock"),
    path("people/<slug:slug>/birthday", views.set_birthday, name="set_birthday"),
    path("points", views.points, name="points"),
    path("screens", views.screens, name="screens"),
    path("screens/<int:device_id>/revoke", views.revoke_screen, name="revoke_screen"),
    path("themes", views.themes, name="themes"),
    path("themes/events/add", views.theme_event_add, name="theme_event_add"),
    path(
        "themes/events/<int:event_id>/delete",
        views.theme_event_delete,
        name="theme_event_delete",
    ),
    # The same address: GET shows the "Are you sure?" page, POST deletes.
    path(
        "themes/events/<int:event_id>/delete",
        views.theme_event_delete,
        name="theme_event_confirm_delete",
    ),
    path("activity", views.activity, name="activity"),
]
