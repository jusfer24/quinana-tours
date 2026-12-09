"""Envía a HubSpot lo que está PENDIENTE, en dos colas:

- Cotizaciones: Contact + Deal + asociación.
- Viajeros registrados: solo Contact (cuentas y perfiles que aún no piden cotización).

Uso:  python manage.py sincronizar_hubspot [--lote 100] [--solo cotizaciones|contactos]
Pensado para ejecución manual o como Cron Job de Render.
"""

from django.core.management.base import BaseCommand, CommandError

from integrations.hubspot.exceptions import HubSpotConfigError
from integrations.hubspot.facade_Hubspot import CONTACTOS, COTIZACIONES, SincronizadorHubSpot

TITULOS = {COTIZACIONES: "Cotizaciones", CONTACTOS: "Viajeros registrados"}


class Command(BaseCommand):
    help = "Sincroniza con HubSpot las cotizaciones y los viajeros registrados en estado PENDIENTE."

    def add_arguments(self, parser):
        parser.add_argument(
            "--lote", type=int, default=100, help="Registros por consulta a la BD (por defecto 100).",
        )
        parser.add_argument(
            "--solo", choices=["cotizaciones", "contactos"], default=None,
            help="Procesa solo una de las dos colas (por defecto, las dos).",
        )

    def _informe(self, titulo, resumen):
        self.stdout.write(
            f"{titulo} → Pendientes: {resumen['pendientes']} | Procesados: {resumen['procesados']} | "
            f"Completados: {resumen['completados']} | Errores: {resumen['errores']} | "
            f"Omitidos (en uso por otra ejecución): {resumen['omitidos']}"
        )
        return resumen["errores"]

    def handle(self, *args, **options):
        try:
            sincronizador = SincronizadorHubSpot()
        except HubSpotConfigError as exc:
            raise CommandError(str(exc))

        resumenes = sincronizador.sincronizar_todo(lote=options["lote"], solo=options["solo"])
        errores = sum(self._informe(TITULOS[cola], resumen) for cola, resumen in resumenes.items())

        if errores:
            self.stdout.write(self.style.WARNING(
                f"{errores} registro(s) en ERROR: ver docs/integracion-hubspot.md"
            ))
        else:
            self.stdout.write(self.style.SUCCESS("Sincronización terminada."))
