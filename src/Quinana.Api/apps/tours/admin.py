from django.contrib import admin

from .models import Favorito, Regalo, RegaloEntregado, Destination, Tour


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ("name", "created_at")
    search_fields = ("name",)


@admin.register(Tour)
class TourAdmin(admin.ModelAdmin):
    list_display = ("title", "destination", "duration_days", "price_usd")
    list_filter = ("destination",)
    search_fields = ("title",)


@admin.register(Favorito)
class FavoritoAdmin(admin.ModelAdmin):
    list_display = ("usuario", "tour", "creado")
    list_select_related = ("usuario", "tour")


class RegaloEntregadoInline(admin.TabularInline):
    model = RegaloEntregado
    extra = 1
    autocomplete_fields = ("usuario",)
    readonly_fields = ("entregado", "leido")


@admin.register(Regalo)
class RegaloAdmin(admin.ModelAdmin):
    list_display = ("titulo", "descuento_pct", "tour", "vence", "creado")
    inlines = [RegaloEntregadoInline]
