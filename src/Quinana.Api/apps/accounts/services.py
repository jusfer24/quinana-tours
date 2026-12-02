# SOLID (S): reglas del viajero fuera de las vistas; las usan la API del sitio y la ficha de cliente del CRM.

from django.db.models import Count

from tours.models import Categoria, RegaloEntregado, Tour, recomendar_tours

RECOMENDADOS = 3


def perfil_de(user):
    return getattr(user, "perfil_viajero", None)


def favoritos_de(user):
    return list(user.favoritos.filter(tour__publicado=True).values_list("tour_id", flat=True))


def _destino_mas_guardado(favoritos):
    fila = (
        Tour.objects.filter(pk__in=favoritos).values("destination_id")
        .annotate(n=Count("pk")).order_by("-n").first()
    )
    return fila and fila["destination_id"]


def recomendados_para(user, favoritos=()):
    """Los tipos de viaje de sus favoritos suman a sus intereses; sin destino elegido, cuenta el que más guardó."""
    perfil = perfil_de(user)
    intereses = set(perfil.intereses.values_list("pk", flat=True)) if perfil else set()
    destino = perfil.destino_preferido_id if perfil else None
    if favoritos:
        intereses |= set(Categoria.objects.filter(tours__in=favoritos).values_list("pk", flat=True))
        if destino is None:
            destino = _destino_mas_guardado(favoritos)
    if not intereses and destino is None:
        return []
    return [tour.pk for tour in recomendar_tours(intereses, destino, limite=RECOMENDADOS, excluir=favoritos)]


def _datos_regalo(entrega):
    regalo = entrega.regalo
    tour_visible = regalo.tour if regalo.tour and regalo.tour.publicado else None
    return {
        "id": entrega.pk,
        "titulo": regalo.titulo,
        "mensaje": regalo.mensaje,
        "descuento": regalo.descuento_pct,
        "tour": tour_visible.pk if tour_visible else None,
        "tour_titulo": tour_visible.title if tour_visible else "",
        "vence": regalo.vence.isoformat() if regalo.vence else None,
        "leido": entrega.leido is not None,
        "fecha": entrega.entregado.isoformat(),
    }


def regalos_de(user):
    entregas = RegaloEntregado.objects.activos().filter(usuario=user).select_related("regalo", "regalo__tour")
    return [_datos_regalo(e) for e in entregas]
