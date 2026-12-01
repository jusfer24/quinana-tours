"""API de autenticación para los viajeros del sitio público (Astro).

Usa la sesión de Django (cookie `sessionid`, inaccesible para JavaScript) en vez de
tokens. Toda petición que cambia estado exige el token CSRF que entrega CsrfView,
enviado en la cabecera X-CSRFToken.

Los viajeros no son personal (is_staff), así que aunque inicien sesión
no pueden entrar al panel interno (/crm/ responde 403).
"""

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    LoginSerializer,
    PerfilViajeroSerializer,
    RegisterSerializer,
    StaffLoginSerializer,
    datos_perfil,
    guardar_preferencias,
)

User = get_user_model()


def user_data(user):
    return {"email": user.email, "full_name": user.first_name}


def perfil_de(user):
    """Perfil del viajero, o None si todavía no respondió las preferencias."""
    return getattr(user, "perfil_viajero", None)


class CsrfView(APIView):
    """Entrega el token CSRF (y deja la cookie `csrftoken`) antes de cualquier POST."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        account = User.objects.filter(email__iexact=data["email"]).first()
        user = account and authenticate(
            request, username=account.username, password=data["password"]
        )
        if not user:
            # Mismo mensaje si el correo no existe o la contraseña falla: no revela qué cuentas hay.
            return Response(
                {"detail": "Correo o contraseña incorrectos."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        login(request, user)
        if not data["remember"]:
            request.session.set_expiry(0)  # la sesión termina al cerrar el navegador
        return Response(user_data(user))


@method_decorator(csrf_protect, name="dispatch")
class StaffLoginView(APIView):
    """Acceso del equipo que maneja el CRM: usuario de Django y solo cuentas de personal (is_staff)."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = StaffLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = authenticate(request, username=data["username"], password=data["password"])
        if not user or not user.is_staff:
            # Un viajero con contraseña correcta recibe el mismo mensaje: no revela qué cuentas hay.
            return Response(
                {"detail": "Usuario o contraseña incorrectos, o la cuenta no es del equipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        login(request, user)
        request.session.set_expiry(0)  # por seguridad, la sesión del equipo termina al cerrar el navegador
        return Response(user_data(user))


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    """Crea la cuenta sin iniciar sesión: el sitio lleva al viajero a "Iniciar sesión"."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(user_data(user), status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """Usuario de la sesión actual, o null si no hay sesión."""

    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        if not user.is_authenticated:
            return Response({"user": None})
        return Response({"user": user_data(user), "perfil": datos_perfil(perfil_de(user))})


@method_decorator(csrf_protect, name="dispatch")
class PerfilViajeroView(APIView):
    """Preferencias de viaje del viajero con sesión: cómo le gusta viajar.

    Alimenta las recomendaciones del catálogo y, más adelante, el perfil del contacto en
    HubSpot. Solo el dueño de la sesión ve y cambia su propio perfil.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"perfil": datos_perfil(perfil_de(request.user))})

    def patch(self, request):
        serializer = PerfilViajeroSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        perfil = guardar_preferencias(request.user, serializer.validated_data)
        return Response({"perfil": datos_perfil(perfil)})
