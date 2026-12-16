"""Formularios de pedido y de acceso al panel de cocina."""
import re
from urllib.parse import urlparse

from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Order

PHONE_RE = re.compile(r"^[0-9+()\-\s]+$")


class OrderForm(forms.Form):
    """Datos del cliente para generar el pedido. Los precios siempre salen del servidor."""

    customer_name = forms.CharField(
        max_length=100,
        error_messages={
            "required": "Ingresa tu nombre.",
            "max_length": "El nombre es demasiado largo (máximo 100 caracteres).",
        },
    )
    customer_phone = forms.CharField(
        max_length=30,
        error_messages={
            "required": "Ingresa tu teléfono para coordinar la entrega.",
            "max_length": "El teléfono es demasiado largo.",
        },
    )
    delivery_method = forms.ChoiceField(
        choices=Order.DeliveryMethod.choices,
        error_messages={"invalid_choice": "Elige una forma de entrega válida."},
    )
    address = forms.CharField(
        max_length=220,
        required=False,
        error_messages={"max_length": "La dirección es demasiado larga (máximo 220 caracteres)."},
    )
    location_url = forms.URLField(
        max_length=500,
        required=False,
        assume_scheme="https",
        error_messages={
            "invalid": "Pega un enlace de Google Maps válido (por ejemplo https://maps.app.goo.gl/...).",
            "max_length": "El enlace de ubicación es demasiado largo.",
        },
    )
    latitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False)
    longitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False)
    payment_method = forms.ChoiceField(
        choices=(
            (Order.PaymentMethod.MERCADO_PAGO, "Mercado Pago (tarjeta débito/crédito)"),
            (Order.PaymentMethod.ON_SITE, "Pago en el lugar de entrega"),
        ),
        error_messages={"invalid_choice": "Elige un medio de pago válido."},
    )
    notes = forms.CharField(
        max_length=500,
        required=False,
        error_messages={"max_length": "Las notas son demasiado largas (máximo 500 caracteres)."},
    )

    def clean_customer_name(self) -> str:
        name = " ".join(self.cleaned_data["customer_name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Ingresa tu nombre completo.")
        return name

    def clean_customer_phone(self) -> str:
        phone = " ".join(self.cleaned_data["customer_phone"].split())
        digits = re.sub(r"\D", "", phone)
        if not PHONE_RE.match(phone) or not (8 <= len(digits) <= 15):
            raise forms.ValidationError("Ingresa un teléfono válido, por ejemplo +56 9 1234 5678.")
        return phone

    def clean_address(self) -> str:
        return " ".join(self.cleaned_data.get("address", "").split())

    def clean_location_url(self) -> str:
        url = (self.cleaned_data.get("location_url") or "").strip()
        if not url:
            return ""
        host = (urlparse(url).hostname or "").lower()
        allowed = (
            host == "goo.gl"
            or host.endswith(".goo.gl")
            or host == "google.com"
            or host.endswith(".google.com")
            or host == "google.cl"
            or host.endswith(".google.cl")
        )
        if not allowed:
            raise forms.ValidationError(
                "El enlace debe ser de Google Maps (por ejemplo https://maps.app.goo.gl/...)."
            )
        return url

    def clean_notes(self) -> str:
        return " ".join(self.cleaned_data.get("notes", "").split())

    def clean(self):
        cleaned = super().clean()
        delivery_method = cleaned.get("delivery_method")
        address = cleaned.get("address", "")
        if delivery_method == Order.DeliveryMethod.DELIVERY and len(address) < 5:
            self.add_error("address", "Ingresa la dirección de entrega (calle, número y referencias).")
        if delivery_method == Order.DeliveryMethod.PICKUP:
            cleaned["address"] = ""
            cleaned["location_url"] = ""
            cleaned["latitude"] = None
            cleaned["longitude"] = None
        else:
            latitude = cleaned.get("latitude")
            longitude = cleaned.get("longitude")
            if (latitude is None) != (longitude is None):
                self.add_error("location_url", "La ubicación del mapa está incompleta. Intenta usar tu ubicación nuevamente.")
            elif latitude is not None and longitude is not None:
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    self.add_error("location_url", "Las coordenadas de ubicación no son válidas.")
        return cleaned

    def errors_flat(self) -> dict[str, list[str]]:
        """Errores listos para JSON: {campo: [mensajes]}."""
        flat: dict[str, list[str]] = {}
        for field, errors in self.errors.get_json_data().items():
            flat[field] = [error["message"] for error in errors]
        return flat


class KitchenAuthenticationForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "Usuario o contraseña incorrectos. Revisa tus datos e inténtalo de nuevo.",
        "inactive": "Esta cuenta está desactivada.",
    }
