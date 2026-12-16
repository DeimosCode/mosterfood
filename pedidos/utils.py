"""Utilidades compartidas: formato de montos y mensajes de WhatsApp."""
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from django.conf import settings


def format_clp(value) -> str:
    """Formatea un monto en pesos chilenos: 5990 -> '$5.990'."""
    try:
        amount = int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError):
        amount = 0
    return "${:,.0f}".format(amount).replace(",", ".")


def public_menu_url(request) -> str:
    """URL absoluta del menú público (la que se comparte por WhatsApp)."""
    base = getattr(settings, "PUBLIC_BASE_URL", "")
    if base:
        return f"{base}/"
    return request.build_absolute_uri("/")


def build_order_whatsapp_message(order, business_name: str) -> str:
    """Resumen legible del pedido para enviarlo por WhatsApp al negocio."""
    lines = [
        f"¡Hola {business_name}! 👋 Acabo de hacer un pedido:",
        "",
        f"*Pedido {order.code}*",
    ]
    for item in order.items.all():
        line = f"• {item.quantity} × {item.product_name} — {format_clp(item.line_total)}"
        if item.notes:
            line += f"\n   Nota: {item.notes}"
        lines.append(line)
    lines.append("")
    lines.append(f"Subtotal: {format_clp(order.subtotal or order.total)}")
    if order.delivery_fee:
        lines.append(f"Delivery: {format_clp(order.delivery_fee)}")
    lines.append(f"*Total: {format_clp(order.total)}*")
    lines.append("")
    lines.append(f"*Entrega:* {order.get_delivery_method_display()}")
    if order.delivery_method == order.DeliveryMethod.DELIVERY:
        lines.append(f"*Dirección:* {order.address}")
        if order.map_url:
            lines.append(f"*Ubicación en mapa:* {order.map_url}")
    lines.append(f"*Pago:* {order.get_payment_method_display()}")
    if order.is_on_site:
        lines.append(f"*Monto a pagar al recibir:* {format_clp(order.amount_to_collect)}")
    else:
        lines.append(f"*Estado del pago:* {order.get_payment_status_display()}")
    if order.notes:
        lines.append(f"*Notas:* {order.notes}")
    lines.append("")
    lines.append(f"*Cliente:* {order.customer_name}")
    lines.append(f"*Teléfono:* {order.customer_phone}")
    lines.append("")
    lines.append("¡Gracias! 🙌")
    return "\n".join(lines)


def build_courier_message(order, business_name: str) -> str:
    """Aviso listo para enviar al celular del repartidor con todo lo necesario."""
    lines = [
        f"🛵 *Nuevo delivery {business_name}*",
        "",
        f"*Pedido {order.display_code}* · {order.get_status_display()}",
        f"*Dirección:* {order.address}",
    ]
    if order.map_url:
        lines.append(f"*Ubicación en mapa:* {order.map_url}")
    lines.extend([
        f"*Cliente:* {order.customer_name} · {order.customer_phone}",
        "",
        "*Llevar en la bolsa:*",
    ])
    for item in order.items.all():
        line = f"• {item.quantity} × {item.product_name}"
        if item.notes:
            line += f" (📝 {item.notes})"
        lines.append(line)
        if item.product and item.product.description:
            lines.append(f"   Ingredientes: {item.product.description}")
    if order.notes:
        lines.append("")
        lines.append(f"*Comentarios del cliente:* {order.notes}")
    lines.append("")
    if order.is_on_site:
        lines.append(f"*COBRAR AL ENTREGAR:* {format_clp(order.amount_to_collect)}")
    else:
        lines.append(f"*Pago:* {order.get_payment_method_display()} ({order.get_payment_status_display()})")
    lines.append(f"*Total del pedido:* {format_clp(order.total)}")
    return "\n".join(lines)


def build_customer_courier_message(order, business_name: str) -> str:
    """Mensaje para que el repartidor avise al cliente que va en camino."""
    return (
        f"¡Hola {order.customer_name}! 👋 Soy tu repartidor de {business_name}. "
        f"Voy en camino con tu pedido {order.display_code}. "
        "Llego en unos minutos, por favor mantente atento a tu teléfono."
    )


def build_whatsapp_url(phone: str, message: str) -> str:
    """Devuelve un enlace wa.me. Si no hay teléfono, abre el selector de contacto."""
    base = f"https://wa.me/{phone}" if phone else "https://wa.me/"
    return f"{base}?text={quote(message)}"


def build_menu_share_message(menu_url: str, business_name: str) -> str:
    return (
        f"¡Hola! 👋 ¿Qué se te antoja hoy? 🍔🥩🌭🍟\n"
        f"Arma tu pedido en línea en {business_name}: hamburguesas, churrascos, "
        f"completos y papas fritas. Delivery o retiro, con pago Mercado Pago o al recibir:\n\n"
        f"{menu_url}"
    )
