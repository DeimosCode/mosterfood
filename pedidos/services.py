"""Lógica de negocio: creación de pedidos a partir del carrito."""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Order, OrderItem


@transaction.atomic
def create_order(cart, data: dict) -> Order:
    """Crea el pedido con copia de nombres y precios, y vacía el carrito."""
    items, subtotal = cart.detailed_items()
    if not items:
        raise ValidationError("Tu pedido está vacío. Agrega productos del menú antes de confirmar.")

    delivery_method = data["delivery_method"]
    delivery_fee = (
        Decimal(settings.DELIVERY_FEE)
        if delivery_method == Order.DeliveryMethod.DELIVERY
        else Decimal("0")
    )
    order = Order.objects.create(
        customer_name=data["customer_name"],
        customer_phone=data["customer_phone"],
        delivery_method=delivery_method,
        address=data.get("address", "") if delivery_method == Order.DeliveryMethod.DELIVERY else "",
        location_url=(
            data.get("location_url", "")
            if delivery_method == Order.DeliveryMethod.DELIVERY
            else ""
        ),
        latitude=(
            data.get("latitude")
            if delivery_method == Order.DeliveryMethod.DELIVERY
            else None
        ),
        longitude=(
            data.get("longitude")
            if delivery_method == Order.DeliveryMethod.DELIVERY
            else None
        ),
        payment_method=data["payment_method"],
        notes=data.get("notes", ""),
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=subtotal + delivery_fee,
        status=Order.Status.PENDING,
    )
    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                product_id=item["product_id"],
                product_name=item["name"],
                unit_price=item["price"],
                quantity=item["qty"],
                notes=item["notes"],
            )
            for item in items
        ]
    )
    cart.clear()
    return order
