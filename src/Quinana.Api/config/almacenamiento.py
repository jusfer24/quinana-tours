VARIABLES_R2 = ("R2_BUCKET", "R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_PUBLIC_DOMAIN")


def almacenamiento_de_fotos(env, en_tests=False):
    """Fotos del CRM en Cloudflare R2 si están sus variables; si no, en media/."""
    # Los tests nunca usan R2, aunque el .env local tenga las variables: subirían fotos al bucket real.
    if en_tests or not env.get("R2_BUCKET"):
        return {"BACKEND": "django.core.files.storage.FileSystemStorage"}

    faltan = [nombre for nombre in VARIABLES_R2 if not env.get(nombre)]
    if faltan:
        raise RuntimeError(f"Falta configurar R2: {', '.join(faltan)}")

    return {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env["R2_BUCKET"],
            "endpoint_url": env["R2_ENDPOINT"],
            "access_key": env["R2_ACCESS_KEY_ID"],
            "secret_key": env["R2_SECRET_ACCESS_KEY"],
            "region_name": "auto",
            "signature_version": "s3v4",
            # El bucket es público por su dominio r2.dev: las URL no llevan firma ni caducan.
            "custom_domain": env["R2_PUBLIC_DOMAIN"].removeprefix("https://").rstrip("/"),
            "querystring_auth": False,
            "file_overwrite": False,
        },
    }
