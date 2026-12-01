"""Envía a HubSpot lo que está PENDIENTE, en dos colas:

- Cotizaciones: Contact + Deal + asociación.
- Viajeros registrados: solo Contact (cuentas y perfiles que aún no piden cotización).

Uso:  python manage.py sincronizar_hubspot [--lote 100] [--solo cotizaciones|contactos]
Pensado para ejecución manual o como Cron Job de Render.
"""

from django.core.management.base import BaseCommand, CommandError

from integrations.hubspot.client import HubSpotClient
from integrations.hubspot.exceptions import HubSpotConfigError
from integrations.hubspot.services import (
    sincronizar_contactos_pendientes,
    sincronizar_pendientes,
)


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
            client = HubSpotClient()
        except HubSpotConfigError as exc:
            raise CommandError(str(exc))

        lote = max(1, options["lote"])
        solo = options["solo"]
        errores = 0
        if solo != "contactos":
            errores += self._informe("Cotizaciones", sincronizar_pendientes(client, tamano_lote=lote))
        if solo != "cotizaciones":
            errores += self._informe(
                "Viajeros registrados", sincronizar_contactos_pendientes(client, tamano_lote=lote),
            )

        if errores:
            self.stdout.write(self.style.WARNING(
                f"{errores} registro(s) en ERROR: ver docs/integracion-hubspot.md"
            ))
        else:
            self.stdout.write(self.style.SUCCESS("Sincronización terminada."))
