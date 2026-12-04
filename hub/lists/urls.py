from django.urls import path

from hub.lists import views

app_name = "lists"

urlpatterns = [
    path("shopping", views.shopping_view, name="shopping"),
    path("shopping/items", views.shopping_items, name="shopping_items"),
    path("notes", views.notes_view, name="notes"),
    path("notes/preview", views.notes_preview, name="notes_preview"),
    path("notes/items", views.notes_action, name="notes_items"),
]
