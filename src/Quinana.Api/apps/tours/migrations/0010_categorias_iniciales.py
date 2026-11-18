"""Crea las categorías iniciales que falten (Aventura, Naturaleza y fauna, Cultura, Playa,
Crucero y Lujo) y se las asigna a los tours de ejemplo que ya existan sin categoría.
Ver tours/datos. «Cultura» usa el slug «cultural» de HubSpot: si existía con «cultura», se
renombra (o se une a «cultural» si ya existen las dos).
"""

from django.db import migrations

from tours.datos import completar_categorias


def forwards(apps, schema_editor):
    Categoria = apps.get_model("tours", "Categoria")
    vieja = Categoria.objects.filter(slug="cultura").first()
    if vieja is not None:
        nueva = Categoria.objects.filter(slug="cultural").first()
        if nueva is None:
            vieja.slug = "cultural"
            vieja.save(update_fields=["slug"])
        else:
            for tour in vieja.tours.all():
                tour.categorias.add(nueva)
            for perfil in vieja.perfiles.all():
                perfil.intereses.add(nueva)
            vieja.delete()
    completar_categorias(Categoria, apps.get_model("tours", "Tour"))


class Migration(migrations.Migration):
    dependencies = [
        ("tours", "0009_campos_de_categoria"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
