"""
Accounts whose person chooses the password at the first sign-in (D33).

`manage.py add_staff` makes the account with FIRST_LOGIN as its password: an
unusable password (Django never accepts it at login) that marks "not chosen
yet". Typing that username on the sign-in page, password empty, opens "Choose
your password"; after that it is a normal account. Only on the shop computer,
so nobody on the Wi-Fi can claim an account first.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render

from .backups import on_this_computer

FIRST_LOGIN = "!set-at-first-login"
SESSION_KEY = "first_login_user"


def waiting_for_password(username: str):
    """The active account with this username whose password is not chosen yet, or None."""
    if not username:
        return None
    return get_user_model().objects.filter(username=username, is_active=True, password=FIRST_LOGIN).first()


class ShopLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        user = waiting_for_password(request.POST.get("username", "").strip())
        if user is not None:
            if not on_this_computer(request):
                messages.error(request, "Choose your first password on the shop computer, then sign in here.")
                return redirect("login")
            request.session[SESSION_KEY] = user.pk
            return redirect("first_password")
        return super().post(request, *args, **kwargs)


def first_password(request):
    user = get_user_model().objects.filter(pk=request.session.get(SESSION_KEY), password=FIRST_LOGIN).first()
    if user is None or not on_this_computer(request):
        return redirect("login")
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        request.session.pop(SESSION_KEY, None)
        login(request, user)
        messages.success(request, f"Welcome, {user.get_username()}. Your password is set; use it from now on.")
        return redirect("inventory:dashboard")
    return render(request, "registration/first_password.html", {"form": form, "first_user": user})
