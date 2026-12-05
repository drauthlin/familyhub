from django.urls import path

from hub.chores import views

app_name = "chores"

urlpatterns = [
    path("<int:chore_id>/mark", views.mark_chore, name="mark"),
    path("approvals", views.approvals_view, name="approvals"),
    path("approvals/review", views.approvals_action, name="approvals_review"),
]
