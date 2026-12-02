from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from rest_framework import serializers

from tours.models import Categoria, Destination, PerfilViajero, marcar_contacto_pendiente

User = get_user_model()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)
    remember = serializers.BooleanField(default=False)


class StaffLoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(trim_whitespace=False)


class PerfilViajeroSerializer(serializers.Serializer):
    """Por slug y nombre, no por id: el sitio no depende de las claves de la base de datos."""

    destino_preferido = serializers.SlugRelatedField(
        slug_field="name",
        queryset=Destination.objects.all(),
        required=False,
        allow_null=True,
    )
    intereses = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=Categoria.objects.all(),
        many=True,
        required=False,
    )
    frecuencia_viaje = serializers.ChoiceField(
        choices=PerfilViajero.Frecuencia.choices, required=False, allow_blank=True,
    )
    canal_preferido = serializers.ChoiceField(
        choices=PerfilViajero.Canal.choices, required=False, allow_blank=True,
    )


@transaction.atomic
def guardar_preferencias(usuario, datos):
    """Solo escribe los campos recibidos: una respuesta parcial no borra el resto."""
    datos = dict(datos)
    intereses = datos.pop("intereses", None)
    perfil, _ = PerfilViajero.objects.get_or_create(usuario=usuario)
    if datos:
        for campo, valor in datos.items():
            setattr(perfil, campo, valor)
        perfil.save()
    if intereses is not None:
        perfil.intereses.set(intereses)
    marcar_contacto_pendiente(usuario)
    return perfil


def datos_perfil(perfil):
    if perfil is None:
        return None
    return {
        "destino_preferido": perfil.destino_preferido.name if perfil.destino_preferido_id else None,
        "intereses": list(perfil.intereses.values_list("slug", flat=True)),
        "frecuencia_viaje": perfil.frecuencia_viaje,
        "canal_preferido": perfil.canal_preferido,
    }


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=150)
    password = serializers.CharField(trim_whitespace=False)
    preferencias = PerfilViajeroSerializer(required=False)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Ya existe una cuenta con este correo.")
        return value

    def validate(self, attrs):
        user = User(username=attrs["email"], email=attrs["email"], first_name=attrs["full_name"])
        try:
            validate_password(attrs["password"], user)
        except ValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        # El correo hace de nombre de usuario.
        user = User.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data["full_name"],
        )
        if validated_data.get("preferencias"):
            guardar_preferencias(user, validated_data["preferencias"])
        else:
            marcar_contacto_pendiente(user)
        return user
