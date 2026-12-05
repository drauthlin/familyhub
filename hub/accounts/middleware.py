"""Signed-in sessions end after ACCOUNT_SESSION_HOURS, or ACCOUNT_IDLE_MINUTES idle."""

from django.conf import settings
from django.contrib.auth import logout

from hub.accounts.security import SESSION_AUTH_AT, SESSION_SEEN
from hub.core import clock


class AccountSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            now = clock.now().timestamp()
            auth_at = request.session.get(SESSION_AUTH_AT)
            seen = request.session.get(SESSION_SEEN, auth_at)
            expired = (
                auth_at is None
                or now - auth_at > settings.ACCOUNT_SESSION_HOURS * 3600
                or now - (seen or 0) > settings.ACCOUNT_IDLE_MINUTES * 60
            )
            if expired:
                logout(request)  # request.user becomes anonymous for this request
            else:
                request.session[SESSION_SEEN] = now
        return self.get_response(request)
