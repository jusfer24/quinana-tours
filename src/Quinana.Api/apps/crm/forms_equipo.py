"""Formularios de Equipo: datos de la persona, su rol y su contraseña."""

from django import forms
from django.contrib.auth import get_user_model, password_validation

from . import roles
from .forms import EstiloPanelMixin

User = get_user_model()


class MiembroForm(EstiloPanelMixin, forms.ModelForm):
    """Alta o edición de una persona del equipo. Al crearla también se pide la contraseña inicial."""

    rol = forms.ChoiceField(label="Rol", required=False, widget=forms.RadioSelect)
    password1 = forms.CharField(label="Contraseña inicial", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repite la contraseña", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "username", "is_active"]
        labels = {
            "first_name": "Nombre",
            "last_name": "Apellido",
            "email": "Correo",
            "username": "Usuario para entrar al panel",
            "is_active": "Puede entrar al panel",
        }
        help_texts = {
            "username": "Con este usuario y su contraseña entra en «Ingresar al panel». Sin espacios.",
            "is_active": "Desmárcalo si la persona ya no trabaja con el equipo: no podrá entrar, pero su historial se conserva.",
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        self.fields["rol"].choices = [(clave, nombre) for clave, nombre, _ in roles.opciones()]
        self.descripciones = {clave: descripcion for clave, _, descripcion in roles.opciones()}
        self.fields["email"].required = True
        self.fields["first_name"].required = True
        for nombre in ("rol", "is_active"):
            self.fields[nombre].widget.attrs.pop("class", None)
        if self.instance.pk:
            # Al editar, la contraseña se cambia aparte («Cambiar contraseña»).
            del self.fields["password1"], self.fields["password2"]
            self.initial["rol"] = roles.rol_de(self.instance)
            if self.es_uno_mismo:
                # Nadie se quita a sí mismo el acceso ni la administración (evita quedarse fuera).
                self.fields["is_active"].disabled = True
                self.fields["rol"].disabled = True
        else:
            del self.fields["is_active"]
            self.initial.setdefault("rol", "ventas")

    @property
    def es_uno_mismo(self):
        return bool(self.instance.pk and self.editor and self.instance.pk == self.editor.pk)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        otros = User.objects.filter(email__iexact=email, is_staff=True).exclude(pk=self.instance.pk)
        if otros.exists():
            raise forms.ValidationError("Ya hay una persona del equipo con ese correo.")
        return email

    def clean(self):
        data = super().clean()
        if "password1" in self.fields:
            p1, p2 = data.get("password1"), data.get("password2")
            if p1 and p2 and p1 != p2:
                self.add_error("password2", "Las contraseñas no coinciden.")
            elif p1:
                try:
                    password_validation.validate_password(p1, self.instance)
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = True
        if "password1" in self.fields:
            user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
            if not self.fields["rol"].disabled:
                roles.asignar_rol(user, self.cleaned_data.get("rol") or roles.SOLO_CONSULTA)
        return user


class ContrasenaForm(EstiloPanelMixin, forms.Form):
    password1 = forms.CharField(label="Nueva contraseña", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repite la contraseña", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif p1:
            try:
                password_validation.validate_password(p1, self.user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return data
