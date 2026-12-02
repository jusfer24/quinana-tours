"""Roles del equipo del CRM: cada persona tiene uno (un grupo de Django con sus permisos).

Los permisos son los que ya piden las pantallas del CRM (permission_required y perms.* en las
plantillas). Los grupos se crean o se ponen al día con asegurar_roles(): no hace falta tocarlos
en el admin de Django. Sin rol, la persona puede ver el CRM pero no cambiar nada.
"""

from django.contrib.auth.models import Group, Permission

SOLO_CONSULTA = ""

VENTAS = [
    "tours.add_leadcotizacion",
    "tours.change_leadcotizacion",
    "tours.add_pagohito",
    "tours.add_regalo",
    "tours.delete_regalo",
]
CATALOGO = [
    "tours.add_tour", "tours.change_tour", "tours.delete_tour",
    "tours.add_destination", "tours.change_destination", "tours.delete_destination",
    "tours.add_categoria", "tours.change_categoria", "tours.delete_categoria",
]
EQUIPO = ["auth.view_user", "auth.add_user", "auth.change_user"]

# clave: (nombre del grupo, descripción, permisos)
ROLES = {
    "administracion": (
        "Administración",
        "Todo el CRM y la gestión del equipo: agrega personas, cambia roles y contraseñas.",
        VENTAS + CATALOGO + EQUIPO,
    ),
    "ventas": (
        "Ventas",
        "Cotizaciones, clientes y beneficios: registra, mueve y cierra cotizaciones, anota pagos y envía beneficios.",
        VENTAS,
    ),
    "catalogo": (
        "Catálogo",
        "Contenido del sitio: crea, edita y elimina tours, destinos y categorías.",
        CATALOGO,
    ),
}
NOMBRES = {clave: nombre for clave, (nombre, _, _) in ROLES.items()}


def opciones():
    """Opciones del formulario: los roles y «Solo consulta», con su descripción."""
    return [(clave, nombre, descripcion) for clave, (nombre, descripcion, _) in ROLES.items()] + [
        (SOLO_CONSULTA, "Solo consulta", "Ve cotizaciones, clientes y el catálogo, pero no cambia nada."),
    ]


def _permisos(codigos):
    permisos = []
    for codigo in codigos:
        app, codename = codigo.split(".")
        permisos.append(Permission.objects.get(content_type__app_label=app, codename=codename))
    return permisos


def asegurar_roles():
    """Crea los grupos de los roles (si faltan) y deja sus permisos tal como están definidos aquí."""
    grupos = {}
    for clave, (nombre, _, codigos) in ROLES.items():
        grupo, _ = Group.objects.get_or_create(name=nombre)
        grupo.permissions.set(_permisos(codigos))
        grupos[clave] = grupo
    return grupos


def rol_de(user):
    """Clave del rol de una persona (el primero que tenga), o SOLO_CONSULTA."""
    nombres = set(user.groups.values_list("name", flat=True))
    for clave, nombre in NOMBRES.items():
        if nombre in nombres:
            return clave
    return SOLO_CONSULTA


def asignar_rol(user, clave):
    """Deja a la persona solo con el rol indicado (los demás grupos que no son roles se mantienen)."""
    grupos = asegurar_roles()
    user.groups.remove(*grupos.values())
    if clave in grupos:
        user.groups.add(grupos[clave])
