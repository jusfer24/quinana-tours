import io
import shutil
import tempfile

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from config.almacenamiento import almacenamiento_de_fotos

from .datos import es_foto_inicial, quitar_fotos_perdidas
from .models import Destination

MEDIA_DE_PRUEBA = tempfile.mkdtemp(prefix="quinana-media-")

R2 = {
    "R2_BUCKET": "quinana-media",
    "R2_ENDPOINT": "https://cuenta.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "id",
    "R2_SECRET_ACCESS_KEY": "secreto",
    "R2_PUBLIC_DOMAIN": "https://pub-abc.r2.dev/",
}


def tearDownModule():
    shutil.rmtree(MEDIA_DE_PRUEBA, ignore_errors=True)


class AlmacenamientoDeFotosTests(SimpleTestCase):
    def test_sin_variables_usa_el_disco_local(self):
        self.assertEqual(almacenamiento_de_fotos({})["BACKEND"], "django.core.files.storage.FileSystemStorage")

    def test_con_variables_usa_r2_con_url_publica_sin_firma(self):
        config = almacenamiento_de_fotos(R2)
        self.assertEqual(config["BACKEND"], "storages.backends.s3.S3Storage")
        self.assertEqual(config["OPTIONS"]["custom_domain"], "pub-abc.r2.dev")
        self.assertFalse(config["OPTIONS"]["querystring_auth"])

    def test_los_tests_nunca_usan_r2(self):
        self.assertEqual(almacenamiento_de_fotos(R2, en_tests=True)["BACKEND"], "django.core.files.storage.FileSystemStorage")

    def test_avisa_si_falta_una_variable(self):
        with self.assertRaisesMessage(RuntimeError, "R2_PUBLIC_DOMAIN"):
            almacenamiento_de_fotos({**R2, "R2_PUBLIC_DOMAIN": ""})


class EsFotoInicialTests(SimpleTestCase):
    def test_reconoce_la_inicial_y_sus_copias(self):
        self.assertTrue(es_foto_inicial("destinos/andes.jpg", "andes.jpg"))
        self.assertTrue(es_foto_inicial("destinos/andes_Uj5vach.jpg", "andes.jpg"))

    def test_una_foto_del_equipo_no_es_inicial(self):
        self.assertFalse(es_foto_inicial("destinos/mi-foto.jpg", "andes.jpg"))
        self.assertFalse(es_foto_inicial("destinos/andes_vista.jpg", "andes.jpg"))


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class FotosPerdidasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.andes = Destination.objects.get(name="Andes")

    def test_repone_la_foto_inicial_si_se_perdio_el_archivo(self):
        Destination.objects.filter(pk=self.andes.pk).update(foto="destinos/andes_Uj5vach.jpg")

        salida = io.StringIO()
        call_command("cargar_catalogo", stdout=io.StringIO(), stderr=salida)

        self.andes.refresh_from_db()
        self.assertNotEqual(self.andes.foto.name, "destinos/andes_Uj5vach.jpg")
        self.assertTrue(self.andes.foto.storage.exists(self.andes.foto.name))
        self.assertEqual(salida.getvalue(), "")

    def test_avisa_si_se_perdio_una_foto_del_equipo(self):
        Destination.objects.filter(pk=self.andes.pk).update(foto="destinos/mi-foto.jpg")

        self.assertEqual(quitar_fotos_perdidas(Destination), ["Andes"])
        self.andes.refresh_from_db()
        self.assertFalse(self.andes.foto)

    def test_no_toca_las_fotos_que_existen(self):
        self.andes.foto.save("propia.jpg", ContentFile(b"foto"), save=True)

        self.assertEqual(quitar_fotos_perdidas(Destination), [])
        self.andes.refresh_from_db()
        self.assertTrue(self.andes.foto.name.startswith("destinos/propia"))
