# SOLID (S): es la única clase que borra archivos del storage; las vistas y comandos solo deciden cuándo.
# Antes: borrar_archivos() y FotoMixin en tours/views.py, y el borrado copiado en cargar_catalogo; ver docs/principios-solid-s.md (S.3).
class AlmacenFotos:
    """Django no borra archivos al cambiar o eliminar un registro: sin esto quedarían fotos huérfanas."""

    def __init__(self, campo="foto"):
        self.campo = campo  # el nombre de la casilla donde está la foto (normalmente "foto")

    def guardada(self, instancia):
        """Nombre de la foto que hay hoy en la base, antes de guardar el formulario."""
        if not instancia.pk:  # si el registro es nuevo, todavía no tiene foto anterior
            return ""
        return type(instancia).objects.filter(pk=instancia.pk).values_list(self.campo, flat=True).first() or ""

    def reemplazar(self, anterior, instancia):
        actual = getattr(instancia, self.campo)
        if anterior and anterior != actual.name:  # si había una foto y ahora es otra…
            actual.storage.delete(anterior)  # …borra la vieja

    def del_tour(self, tour):  # todas las fotos de un tour: la portada y las de la galería
        return [getattr(tour, self.campo), *[getattr(f, self.campo) for f in tour.galeria.all()]]

    @staticmethod
    def borrar(*archivos):  # el único punto del proyecto que borra fotos del disco
        for archivo in archivos:
            if archivo:  # se salta las casillas vacías
                archivo.storage.delete(archivo.name)
