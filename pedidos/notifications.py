"""Avisos automáticos por WhatsApp Cloud API (Meta) a un número fijo."""
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

from .utils import build_order_whatsapp_message

logger = logging.getLogger(__name__)


def whatsapp_cloud_credentials_configured() -> bool:
    return bool(
        getattr(settings, "WHATSAPP_CLOUD_TOKEN", "")
        and getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
    )


def whatsapp_cloud_configured() -> bool:
    return whatsapp_cloud_credentials_configured() and bool(
        getattr(settings, "ORDER_ALERT_WHATSAPP", "")
    )


def _post_whatsapp_payload(payload: dict) -> bool:
    """Envía un payload ya armado a WhatsApp Cloud API. Devuelve True si se aceptó."""
    if not (getattr(settings, "WHATSAPP_CLOUD_TOKEN", "") and getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")):
        return False
    version = getattr(settings, "WHATSAPP_API_VERSION", "v25.0") or "v25.0"
    url = f"https://graph.facebook.com/{version}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.WHATSAPP_CLOUD_TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=8) as response:
            return 200 <= int(getattr(response, "status", 200)) < 300
    except HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        logger.warning(
            "WhatsApp Cloud API respondió HTTP %s al enviar un mensaje: %s",
            exc.code,
            detail,
        )
    except (URLError, TimeoutError, ValueError) as exc:
        logger.warning("No se pudo enviar el aviso automático por WhatsApp: %s", exc)
    return False


def _normalize_phone(phone: str) -> str:
    return "".join(ch for ch in str(phone or "") if ch.isdigit())


def send_whatsapp_message(phone: str, body: str) -> bool:
    """Envía un mensaje de texto con WhatsApp Cloud API. Devuelve True si se aceptó."""
    digits = _normalize_phone(phone)
    if not digits:
        return False
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": digits,
        "type": "text",
        "text": {"preview_url": False, "body": str(body)[:4096]},
    }
    return _post_whatsapp_payload(payload)


def notify_order_whatsapp(order) -> bool:
    """Envía el resumen del pedido al número fijo configurado y marca el envío."""
    if not whatsapp_cloud_configured():
        logger.warning(
            "Aviso automático por WhatsApp omitido para el pedido %s: faltan "
            "WHATSAPP_CLOUD_TOKEN, WHATSAPP_PHONE_NUMBER_ID o ORDER_ALERT_WHATSAPP.",
            order.display_code,
        )
        return False
    account = settings.ORDER_ALERT_WHATSAPP
    body = build_order_whatsapp_message(order, settings.BUSINESS_NAME)
    sent = send_whatsapp_message(account, body)
    if sent and not order.whatsapp_notified:
        order.whatsapp_notified = True
        order.save(update_fields=["whatsapp_notified", "updated_at"])
    return sent
