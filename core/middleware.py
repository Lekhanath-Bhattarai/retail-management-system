from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import resolve_url

from .db import set_audit_user


class AuditContextMiddleware:
    """
    Records the logged-in user on the database connection at the start of
    every request, so audit-log rows written by triggers know who acted.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        set_audit_user(user.pk if user is not None and user.is_authenticated else None)
        return self.get_response(request)


class PopupMiddleware:
    """
    A form opened in a popup over a page (static/js/popup-form.js) is fetched with
    "X-Popup: 1". When saving it redirects, the reply becomes 204 with the target in
    X-Popup-Go: the script then reloads the page or goes there, and the message shows.
    A redirect to the sign-in page is left alone, so the script opens the normal page.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.headers.get("X-Popup") == "1"
            and response.status_code in (301, 302, 303)
            and not response["Location"].startswith(resolve_url(settings.LOGIN_URL))
        ):
            # Inside MessageMiddleware: the message is stored with this reply all the same.
            done = HttpResponse(status=204)
            done["X-Popup-Go"] = response["Location"]
            return done
        return response
