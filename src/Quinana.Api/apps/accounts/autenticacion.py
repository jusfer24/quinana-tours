from abc import ABC, abstractmethod

from django.contrib.auth import authenticate, get_user_model, login

from .serializers import LoginSerializer, StaffLoginSerializer

User = get_user_model()


# SOLID (L): LoginBaseView usa cualquier Autenticador sin saber si es de viajeros o del equipo; ambos cumplen el mismo contrato.
# Antes: LoginView y StaffLoginView repetían validar, comprobar, iniciar sesión y responder; ver docs/principios-solid-l.md (L.2).
class Autenticador(ABC):
    """Contrato: entrar(datos) devuelve el usuario con la sesión iniciada, o None con mensaje_error listo para mostrar."""

    serializer_class = None  # qué datos pide el formulario de acceso
    mensaje_error = ""  # mismo mensaje para cualquier fallo: no revela qué cuentas existen

    def __init__(self, request):
        self.request = request
        self.datos = {}

    def entrar(self, datos):  # la receta común, escrita una sola vez
        serializer = self.serializer_class(data=datos)
        serializer.is_valid(raise_exception=True)  # datos mal formados → error 400 automático
        self.datos = serializer.validated_data
        user = self.verificar()  # 1. ¿quién es y puede entrar? (cada hija a su manera)
        if user is None:
            return None
        login(self.request, user)  # 2. inicia la sesión (igual para todos)
        self.configurar_sesion()  # 3. cuánto dura la sesión (cada hija a su manera)
        return user

    @abstractmethod
    def verificar(self):
        """OBLIGATORIO: devuelve el usuario si las credenciales son válidas y puede entrar; si no, None."""

    @abstractmethod
    def configurar_sesion(self):
        """OBLIGATORIO: ajusta la duración de la sesión recién iniciada."""


class AutenticadorViajero(Autenticador):
    """Los viajeros entran con su email y pueden pedir que se les recuerde."""

    serializer_class = LoginSerializer
    mensaje_error = "Correo o contraseña incorrectos."

    def verificar(self):
        cuenta = User.objects.filter(email__iexact=self.datos["email"]).first()  # busca la cuenta por email
        if cuenta is None:
            return None
        return authenticate(self.request, username=cuenta.username, password=self.datos["password"])

    def configurar_sesion(self):
        if not self.datos["remember"]:  # sin «recordarme», la sesión termina al cerrar el navegador
            self.request.session.set_expiry(0)


class AutenticadorEquipo(Autenticador):
    """El equipo entra con su usuario y solo si la cuenta es del personal."""

    serializer_class = StaffLoginSerializer
    mensaje_error = "Usuario o contraseña incorrectos, o la cuenta no es del equipo."

    def verificar(self):
        user = authenticate(self.request, username=self.datos["username"], password=self.datos["password"])
        return user if user and user.is_staff else None  # un viajero no entra al CRM aunque su clave sea correcta

    def configurar_sesion(self):
        self.request.session.set_expiry(0)  # el CRM nunca recuerda la sesión: expira al cerrar el navegador
