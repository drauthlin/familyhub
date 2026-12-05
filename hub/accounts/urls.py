from django.urls import path

from hub.accounts import views

app_name = "accounts"

urlpatterns = [
    path("login", views.login_view, name="login"),
    path("login/code", views.login_code_view, name="login_code"),
    path("logout", views.logout_view, name="logout"),
    path("confirm", views.reauth_view, name="reauth"),
    path("security", views.security_view, name="security"),
    path("security/app", views.totp_setup_view, name="totp_setup"),
    path("security/passkeys/<int:pk>/remove", views.passkey_remove_view, name="passkey_remove"),
]
