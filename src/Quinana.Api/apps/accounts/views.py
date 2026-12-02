"""Sesión de Django (cookie httpOnly) en vez de tokens; todo POST exige X-CSRFToken."""

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Count
from django.utils import timezone
from tours.models import Categoria, Favorito, RegaloEntregado, Tour, bienvenida_pendiente, recomendar_tours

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
    return getattr(user, "perfil_viajero", None)


RECOMENDADOS = 3


def favoritos_de(user):
    return list(user.favoritos.filter(tour__publicado=True).values_list("tour_id", flat=True))


def recomendados_para(user, favoritos=()):
    """Los tipos de viaje de sus favoritos suman a sus intereses; sin destino elegido, cuenta el que más guardó."""
    perfil = perfil_de(user)
    intereses = set(perfil.intereses.values_list("pk", flat=True)) if perfil else set()
    destino = perfil.destino_preferido_id if perfil else None
    if favoritos:
        intereses |= set(Categoria.objects.filter(tours__in=favoritos).values_list("pk", flat=True))
        if destino is None:
            mas_guardado = (
                Tour.objects.filter(pk__in=favoritos).values("destination_id")
                .annotate(n=Count("pk")).order_by("-n").first()
            )
            destino = mas_guardado and mas_guardado["destination_id"]
    if not intereses and destino is None:
        return []
    return [tour.pk for tour in recomendar_tours(intereses, destino, limite=RECOMENDADOS, excluir=favoritos)]


def regalos_de(user):
    entregas = RegaloEntregado.objects.activos().filter(usuario=user).select_related("regalo", "regalo__tour")
    return [
        {
            "id": e.pk,
            "titulo": e.regalo.titulo,
            "mensaje": e.regalo.mensaje,
            "descuento": e.regalo.descuento_pct,
            "tour": e.regalo.tour_id if e.regalo.tour and e.regalo.tour.publicado else None,
            "tour_titulo": e.regalo.tour.title if e.regalo.tour and e.regalo.tour.publicado else "",
            "vence": e.regalo.vence.isoformat() if e.regalo.vence else None,
            "leido": e.leido is not None,
            "fecha": e.entregado.isoformat(),
        }
        for e in entregas
    ]


class CsrfView(APIView):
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
            # Mismo mensaje en ambos casos: no revela qué cuentas existen.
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
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = StaffLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = authenticate(request, username=data["username"], password=data["password"])
        if not user or not user.is_staff:
            # Mismo mensaje: no revela qué cuentas existen.
            return Response(
                {"detail": "Usuario o contraseña incorrectos, o la cuenta no es del equipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        login(request, user)
        request.session.set_expiry(0)  # expira al cerrar el navegador
        return Response(user_data(user))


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


@method_decorator(csrf_protect, name="dispatch")
class FavoritosView(APIView):
    permission_classes = [IsAuthenticated]

    def respuesta(self, request, codigo=status.HTTP_200_OK):
        favoritos = favoritos_de(request.user)
        return Response({"favoritos": favoritos, "recomendados": recomendados_para(request.user, favoritos)}, status=codigo)

    def get(self, request):
        return self.respuesta(request)

    def post(self, request):
        tour = Tour.objects.filter(pk=request.data.get("tour"), publicado=True).first()
        if tour is None:
            return Response({"detail": "Ese tour no existe."}, status=status.HTTP_400_BAD_REQUEST)
        _, creado = Favorito.objects.get_or_create(usuario=request.user, tour=tour)
        return self.respuesta(request, status.HTTP_201_CREATED if creado else status.HTTP_200_OK)


@method_decorator(csrf_protect, name="dispatch")
class FavoritoView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, tour_id):
        Favorito.objects.filter(usuario=request.user, tour_id=tour_id).delete()
        return FavoritosView().respuesta(request)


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
