"""Integración con Mercado Pago Checkout Pro mediante la API de Orders.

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
    """Error al comunicarse con Mercado Pago o al crear/consultar una order."""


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


def create_checkout_order(order, return_url: str) -> dict:
    """Crea una order de Checkout Pro y devuelve la respuesta de Mercado Pago.

    La respuesta incluye el ``id`` de la order (``ORD...``) y la
    ``checkout_url`` a la que se debe redirigir al comprador.
    """
    if not mercado_pago_configured():
        raise MercadoPagoError("Mercado Pago no está configurado.")
    if not return_url.startswith("https://"):
        raise MercadoPagoError(
            "Mercado Pago exige una URL pública HTTPS para volver al pedido. "
            "Configura PUBLIC_BASE_URL con tu dominio o un túnel público."
        )

    amount = str(int(order.total))
    payload = {
        "type": "online",
        "processing_mode": "manual",
        "total_amount": amount,
        "external_reference": str(order.token),
        "description": f"Pedido {order.display_code} · {settings.BUSINESS_NAME}",
        "items": [
            {
                "title": f"Pedido {order.display_code} · {settings.BUSINESS_NAME}",
                "quantity": 1,
                "unit_price": amount,
            }
        ],
        "config": {
            "online": {
                "success_url": return_url,
                "failure_url": return_url,
                "pending_url": return_url,
                "auto_return": "approved",
            }
        },
    }
    result = _call(
        "POST",
        "/v1/orders",
        payload,
        idempotency_key=f"monsterfood-order-{order.token}",
    )
    if not result.get("id") or not result.get("checkout_url"):
        raise MercadoPagoError("Mercado Pago no devolvió el ID o la URL de la order.")
    return result


def checkout_url(order_data: dict) -> str:
    """URL del checkout devuelta por la API de Orders."""
    url = (order_data.get("checkout_url") or "").strip()
    if not url:
        raise MercadoPagoError("Mercado Pago no devolvió la URL de pago.")
    return url


def get_order(order_id) -> dict:
    """Consulta una order por su ID (``ORD...``) en la API de Mercado Pago."""
    if not mercado_pago_configured():
        raise MercadoPagoError("Mercado Pago no está configurado.")
    if not order_id:
        raise MercadoPagoError("Falta el ID de la order de Mercado Pago.")
    order_path = urlparse.quote(str(order_id), safe="")
    return _call("GET", f"/v1/orders/{order_path}")


def verify_webhook_signature(request, data_id: str) -> bool:
    """Valida el header x-signature de Mercado Pago.

    Si no hay `MERCADO_PAGO_WEBHOOK_SECRET` configurado, se acepta la
    notificación (la order todavía se valida contra la API antes de marcarla
    como pagada).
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
