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
