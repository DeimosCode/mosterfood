from django.conf import settings
from django.urls import reverse

from .utils import format_clp

LAST_ORDER_SESSION_KEY = "pedidos_last_order_token"


def business(request):
    """Datos del negocio disponibles en todas las plantillas como `business`."""
    last_order_token = request.session.get(LAST_ORDER_SESSION_KEY, "")
    last_order_url = ""
    if last_order_token:
        last_order_url = reverse("order_success", kwargs={"token": last_order_token})
    return {
        "business": {
            "name": settings.BUSINESS_NAME,
            "tagline": settings.BUSINESS_TAGLINE,
            "whatsapp": settings.BUSINESS_WHATSAPP,
            "has_whatsapp": bool(settings.BUSINESS_WHATSAPP),
            "hours": settings.BUSINESS_HOURS,
            "delivery_fee": settings.DELIVERY_FEE,
            "delivery_fee_display": format_clp(settings.DELIVERY_FEE),
            "courier_whatsapp": settings.COURIER_WHATSAPP,
            "has_courier_whatsapp": bool(settings.COURIER_WHATSAPP),
        },
        "last_order_url": last_order_url,
    }
