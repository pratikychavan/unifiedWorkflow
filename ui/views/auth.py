from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods

from ui.forms import LoginForm


class UiLoginView(LoginView):
    template_name = "ui/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


login_view = UiLoginView.as_view()


@require_http_methods(["GET", "POST"])
def logout_view(request):
    logout(request)
    return redirect(reverse_lazy("ui:login"))
