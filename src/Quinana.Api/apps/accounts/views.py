"""Sesión de Django (cookie httpOnly) en vez de tokens; todo POST exige X-CSRFToken."""

from django.contrib.auth import logout
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from tours.models import Favorito, RegaloEntregado, Tour, bienvenida_pendiente

from .autenticacion import AutenticadorEquipo, AutenticadorViajero
from .serializers import (
    PerfilViajeroSerializer,
    RegisterSerializer,
    datos_perfil,
    guardar_preferencias,
)
from .services import favoritos_de, perfil_de, recomendados_para, regalos_de


def user_data(user):
    return {"email": user.email, "full_name": user.first_name}


class CsrfView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginBaseView(APIView):
    permission_classes = [AllowAny]
    autenticador_class = None  # cada hija dice qué Autenticador usa

    def post(self, request):
        autenticador = self.autenticador_class(request)  # no sabe si es de viajeros o del equipo
        user = autenticador.entrar(request.data)
        if user is None:
            return Response({"detail": autenticador.mensaje_error}, status=status.HTTP_400_BAD_REQUEST)
        return Response(user_data(user))


class LoginView(LoginBaseView):
    autenticador_class = AutenticadorViajero


class StaffLoginView(LoginBaseView):
    autenticador_class = AutenticadorEquipo


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    """No inicia sesión: el sitio lleva al viajero a «Iniciar sesión»."""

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
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        if not user.is_authenticated:
            return Response({"user": None})
        favoritos = favoritos_de(user)
        return Response({
            "user": user_data(user),
            "perfil": datos_perfil(perfil_de(user)),
            "favoritos": favoritos,
            "recomendados": recomendados_para(user, favoritos),
            "regalos": regalos_de(user),
            "bienvenida": bienvenida_pendiente(user),
        })


@method_decorator(csrf_protect, name="dispatch")
class PerfilViajeroView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"perfil": datos_perfil(perfil_de(request.user))})

    def patch(self, request):
        serializer = PerfilViajeroSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        perfil = guardar_preferencias(request.user, serializer.validated_data)
        return Response({"perfil": datos_perfil(perfil)})


# Clean Code: función compartida en vez de instanciar una vista desde otra.
def respuesta_favoritos(user, codigo=status.HTTP_200_OK):
    favoritos = favoritos_de(user)
    return Response({"favoritos": favoritos, "recomendados": recomendados_para(user, favoritos)}, status=codigo)


@method_decorator(csrf_protect, name="dispatch")
class FavoritosView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return respuesta_favoritos(request.user)

    def post(self, request):
        tour = Tour.objects.filter(pk=request.data.get("tour"), publicado=True).first()
        if tour is None:
            return Response({"detail": "Ese tour no existe."}, status=status.HTTP_400_BAD_REQUEST)
        _, creado = Favorito.objects.get_or_create(usuario=request.user, tour=tour)
        return respuesta_favoritos(request.user, status.HTTP_201_CREATED if creado else status.HTTP_200_OK)


@method_decorator(csrf_protect, name="dispatch")
class FavoritoView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, tour_id):
        Favorito.objects.filter(usuario=request.user, tour_id=tour_id).delete()
        return respuesta_favoritos(request.user)


@method_decorator(csrf_protect, name="dispatch")
class RegalosLeidosView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        entregas = RegaloEntregado.objects.filter(usuario=request.user, leido__isnull=True)
        ids = request.data.get("ids")
        if isinstance(ids, list):
            entregas = entregas.filter(pk__in=[i for i in ids if isinstance(i, int)])
        entregas.update(leido=timezone.now())
        return Response({"regalos": regalos_de(request.user)})
