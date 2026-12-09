import time

from tours.models import LeadCotizacion

from .services import Sincronizable

Sync = LeadCotizacion.EstadoSincronizacion


# Patrón (Decorator): envuelve a cualquier Sincronizable, se usa igual que él y le suma reintentos sin tocar su código.
# Antes: _ejecutar() en inmediato.py tenía el bucle de reintentos mezclado con el hilo y los logs; ver docs/patron-decorator.md
class SincronizadorConReintentos(Sincronizable):
    def __init__(self, envuelto, intentos=2, espera_segundos=3):
        if not isinstance(envuelto, Sincronizable):
            raise TypeError("Solo se puede envolver algo que sea Sincronizable.")
        self.envuelto = envuelto  # el sincronizador de verdad (u otro decorador: se pueden apilar)
        self.intentos = intentos
        self.espera_segundos = espera_segundos

    @property
    def modelo(self):  # por fuera se ve igual que el envuelto
        return self.envuelto.modelo

    def sincronizar(self, registro_id):
        resultado = None
        for intento in range(1, self.intentos + 1):
            resultado = self.envuelto.sincronizar(registro_id)  # el trabajo real lo sigue haciendo el envuelto
            if resultado != Sync.ERROR or intento == self.intentos:
                return resultado
            # HubSpot a veces tarda más que el timeout; un segundo intento casi siempre pasa.
            time.sleep(self.espera_segundos)
            # El envuelto solo toma registros PENDIENTE: se devuelve a la cola para que el próximo intento lo vea.
            self.modelo.objects.filter(pk=registro_id, estado_sincronizacion=Sync.ERROR).update(
                estado_sincronizacion=Sync.PENDIENTE
            )
        return resultado
