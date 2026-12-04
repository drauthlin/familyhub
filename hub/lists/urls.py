from django.urls import path

from hub.lists import views

app_name = "lists"

urlpatterns = [
    path("shopping", views.shopping_view, name="shopping"),
    path("shopping/items", views.shopping_items, name="shopping_items"),
]
