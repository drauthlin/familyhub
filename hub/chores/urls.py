from django.urls import path

from hub.chores import views

app_name = "chores"

urlpatterns = [
    path("<int:chore_id>/mark", views.mark_chore, name="mark"),
]
