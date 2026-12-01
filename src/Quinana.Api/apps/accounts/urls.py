from django.urls import path

from .views import (
    CsrfView,
    LoginView,
    LogoutView,
    MeView,
    PerfilViajeroView,
    RegisterView,
    StaffLoginView,
)

urlpatterns = [
    path("csrf/", CsrfView.as_view(), name="api_csrf"),
    path("login/", LoginView.as_view(), name="api_login"),
    path("staff-login/", StaffLoginView.as_view(), name="api_staff_login"),
    path("register/", RegisterView.as_view(), name="api_register"),
    path("logout/", LogoutView.as_view(), name="api_logout"),
    path("me/", MeView.as_view(), name="api_me"),
    path("perfil/", PerfilViajeroView.as_view(), name="api_perfil"),
]
