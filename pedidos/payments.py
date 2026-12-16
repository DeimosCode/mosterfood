"""Integración con Mercado Pago Checkout Pro mediante la API REST oficial.

Si no hay `MERCADO_PAGO_ACCESS_TOKEN`, la tienda usa un simulador local
(`mercado_pago_demo`) para probar todo el flujo sin cobrar dinero real.

Variables de entorno:
- `MERCADO_PAGO_ACCESS_TOKEN`: Access Token de la aplicación de Mercado Pago.
- `MERCADO_PAGO_PUBLIC_KEY`: Public Key (opcional, informativa).
- `MERCADO_PAGO_ENV`: `sandbox` o `production`.
- `MERCADO_PAGO_WEBHOOK_SECRET`: clave secreta del webhook (opcional, recomendada).
"""
import hashlib
import hmac
import json
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from django.conf import settings

API_BASE = "https://api.mercadopago.com"


class MercadoPagoError(Exception):
    """Error al comunicarse con Mercado Pago o al crear/consultar un pago."""


def mercado_pago_configured() -> bool:
    return bool(settings.MERCADO_PAGO_ACCESS_TOKEN)


def _headers(idempotency_key: str = "") -> dict:
    headers = {
        "Authorization": f"Bearer {settings.MERCADO_PAGO_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if idempotency_key:
        headers["X-Idempotency-Key"] = idempotency_key
    return headers


def _call(
    method: str,
    path: str,
    payload: dict | None = None,
    idempotency_key: str = "",
) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urlrequest.Request(
        f"{API_BASE}{path}",
        data=data,
        method=method,
        headers=_headers(idempotency_key),
    )
    try:
        with urlrequest.urlopen(request, timeout=20) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urlerror.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8")
        except Exception:  # pragma: no cover - defensivo
            detail = ""
        raise MercadoPagoError(
            f"Mercado Pago rechazó la solicitud (HTTP {exc.code}). {detail[:300]}"
        ) from exc
    except Exception as exc:  # URLError, timeout, JSON inválido, etc.
        raise MercadoPagoError(
            "No pudimos conectar con Mercado Pago. Revisa tu conexión e inténtalo nuevamente."
        ) from exc


def create_preference(order, return_url: str, notification_url: str) -> dict:
    """Crea una preferencia de Checkout Pro y devuelve la respuesta de Mercado Pago."""
    if not mercado_pago_configured():
        raise MercadoPagoError("Mercado Pago no está configurado.")
    if not return_url.startswith("https://") or not notification_url.startswith("https://"):
        raise MercadoPagoError(
            "Mercado Pago exige una URL pública HTTPS para volver al pedido y recibir "
            "las notificaciones. Configura PUBLIC_BASE_URL con tu dominio o un túnel público."
        )

    payload = {
        "items": [
            {
                "id": str(order.pk),
                "title": f"Pedido {order.display_code} · {settings.BUSINESS_NAME}",
                "description": "Pedido con delivery o retiro",
                "category_id": "food",
                "quantity": 1,
                "currency_id": "CLP",
                "unit_price": float(order.total),
            }
        ],
        "payer": {
            "name": order.customer_name,
        },
        "external_reference": str(order.token),
        "statement_descriptor": "MONSTERFOOD",
        "back_urls": {
            "success": return_url,
            "failure": return_url,
            "pending": return_url,
        },
        "auto_return": "approved",
        "notification_url": notification_url,
        "metadata": {
            "order_id": order.pk,
            "order_code": order.code,
        },
    }
    result = _call(
        "POST",
        "/checkout/preferences",
        payload,
        idempotency_key=f"monsterfood-pref-{order.token}",
    )
    if not result.get("id"):
        raise MercadoPagoError("Mercado Pago no devolvió el ID de la preferencia.")
    return result


def preference_url(preference: dict) -> str:
    """URL de pago de la preferencia.

    Mercado Pago retiró ``sandbox_init_point``: usar esa URL provoca la página
    fatal del checkout. Siempre se debe usar ``init_point``, incluso con
    credenciales de prueba; Mercado Pago decide el modo según el Access Token.
    """
    for key in ("init_point", "sandbox_init_point"):
        url = (preference.get(key) or "").strip()
        if url:
            return url
    raise MercadoPagoError("Mercado Pago no devolvió la URL de pago.")


def get_payment(payment_id) -> dict:
    """Consulta un pago por ID en la API de Mercado Pago."""
    if not mercado_pago_configured():
        raise MercadoPagoError("Mercado Pago no está configurado.")
    if not payment_id:
        raise MercadoPagoError("Falta el ID del pago de Mercado Pago.")
    payment_path = urlparse.quote(str(payment_id), safe="")
    return _call("GET", f"/v1/payments/{payment_path}")


def verify_webhook_signature(request, data_id: str) -> bool:
    """Valida el header x-signature de Mercado Pago.

    Si no hay `MERCADO_PAGO_WEBHOOK_SECRET` configurado, se acepta la
    notificación (el pago todavía se valida contra la API antes de marcarlo
    como pagado).
    """
    secret = settings.MERCADO_PAGO_WEBHOOK_SECRET
    if not secret:
        return True
    signature_header = request.headers.get("x-signature", "")
    request_id = request.headers.get("x-request-id", "")
    if not signature_header or not request_id:
        return False
    parts = {}
    for chunk in signature_header.split(","):
        key, _, value = chunk.strip().partition("=")
        if key and value:
            parts[key] = value
    ts = parts.get("ts", "")
    signature = parts.get("v1", "")
    if not ts or not signature:
        return False
    manifest = f"id:{data_id};request-id:{request_id};ts:{ts};"
    expected = hmac.new(secret.encode("utf-8"), manifest.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.lower())
