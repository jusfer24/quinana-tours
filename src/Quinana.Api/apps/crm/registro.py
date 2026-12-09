# Patrón (Registry): cada hija con clave se apunta sola en la lista de su familia al ser creada.
# Clean Code (DRY): AccionLead y AccionBeneficio heredan este registro en vez de copiarlo; ver docs/patron-command.md
class RegistroPorClave:
    """La madre de cada familia declara su propio _registradas = {}; así las familias no se mezclan."""

    clave = ""  # lo que llega en el campo oculto "accion" del formulario
    _registradas = None  # None a propósito: si una familia olvida su propio {}, falla al arrancar y no se mezcla con otra

    def __init_subclass__(cls, **kwargs):  # se ejecuta solo, al crear cada clase hija…
        super().__init_subclass__(**kwargs)
        if cls._registradas is None:
            raise TypeError(f"{cls.__name__} debe declarar su propio _registradas = {{}}.")
        if cls.clave:  # …la madre de la familia no tiene clave y no se apunta
            cls._registradas[cls.clave] = cls

    @classmethod
    def buscar(cls, clave):  # "¿hay alguna clase que se llame así?"
        return cls._registradas.get(clave)

    @classmethod
    def todas(cls):  # todas las clases apuntadas en esta familia
        return list(cls._registradas.values())
