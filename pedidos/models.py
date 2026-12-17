import uuid
from decimal import Decimal
from urllib.parse import quote

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from .utils import format_clp


class Category(models.Model):
    """Categoría del menú: hamburguesas, pollo asado, bebidas, etc."""

    name = models.CharField("nombre", max_length=80, unique=True)
    slug = models.SlugField("slug", max_length=80, unique=True)
    icon = models.CharField("ícono (emoji)", max_length=8, default="🍽️")
    tagline = models.CharField("frase corta", max_length=140, blank=True)
    order = models.PositiveSmallIntegerField("orden", default=0)
    is_active = models.BooleanField("activa", default=True)

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    """Producto vendible, con precio en pesos chilenos (sin decimales)."""

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="products",
        verbose_name="categoría",
    )
    name = models.CharField("nombre", max_length=120)
    description = models.TextField("descripción", blank=True)
    price = models.DecimalField(
        "precio (CLP)",
        max_digits=8,
        decimal_places=0,
        validators=[MinValueValidator(1)],
    )
    emoji = models.CharField("emoji", max_length=8, blank=True)
    is_featured = models.BooleanField("destacado", default=False)
    is_active = models.BooleanField("activo", default=True)
    order = models.PositiveSmallIntegerField("orden", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "producto"
        verbose_name_plural = "productos"
        ordering = ["category__order", "order", "name"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=1), name="product_price_positive"),
        ]

    def __str__(self):
        return f"{self.name} ({format_clp(self.price)})"

    @property
    def price_clp(self) -> str:
        return format_clp(self.price)

    @property
    def display_emoji(self) -> str:
        return self.emoji or self.category.icon

    def as_dict(self) -> dict:
        return {
            "id": self.pk,
            "name": self.name,
            "description": self.description,
            "emoji": self.display_emoji,
            "price": int(self.price),
            "price_display": self.price_clp,
            "category": self.category.name,
            "category_slug": self.category.slug,
            "featured": self.is_featured,
        }


class Order(models.Model):
    """Pedido realizado por un cliente desde el menú público."""

    class Status(models.TextChoices):
        PENDING = "pendiente", "Pendiente"
        PREPARING = "preparando", "En preparación"
        READY = "listo", "Listo"
        DELIVERED = "entregado", "Entregado"
        CANCELLED = "cancelado", "Cancelado"

    class DeliveryMethod(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        PICKUP = "retiro", "Retiro en local"

    class PaymentMethod(models.TextChoices):
        MERCADO_PAGO = "mercadopago", "Mercado Pago (tarjeta débito/crédito)"
        WEBPAY = "webpay", "Webpay (tarjeta débito/crédito)"
        ON_SITE = "en_lugar", "Pago en el lugar de entrega"

    class PaymentStatus(models.TextChoices):
        PENDING = "pendiente", "Pago pendiente"
        PAID = "pagado", "Pagado"
        FAILED = "fallido", "Pago rechazado"

    token = models.UUIDField("token público", default=uuid.uuid4, unique=True, editable=False)
    customer_name = models.CharField("nombre del cliente", max_length=100)
    customer_phone = models.CharField("teléfono", max_length=30)
    delivery_method = models.CharField(
        "forma de entrega",
        max_length=10,
        choices=DeliveryMethod.choices,
        default=DeliveryMethod.DELIVERY,
    )
    address = models.CharField("dirección de entrega", max_length=220, blank=True)
    location_url = models.URLField(
        "enlace de ubicación (Google Maps)", max_length=500, blank=True
    )
    latitude = models.DecimalField(
        "latitud", max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        "longitud", max_digits=9, decimal_places=6, null=True, blank=True
    )
    payment_method = models.CharField(
        "medio de pago",
        max_length=15,
        choices=PaymentMethod.choices,
        default=PaymentMethod.ON_SITE,
    )
    payment_status = models.CharField(
        "estado del pago",
        max_length=12,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    payment_reference = models.CharField("referencia de pago", max_length=80, blank=True)
    payment_preference_id = models.CharField(
        "ID de preferencia de Mercado Pago", max_length=120, blank=True
    )
    payment_order_id = models.CharField(
        "ID de order de Mercado Pago", max_length=120, blank=True
    )
    webpay_token = models.CharField("token Webpay", max_length=120, blank=True)
    whatsapp_notified = models.BooleanField("aviso automático por WhatsApp enviado", default=False)
    notes = models.CharField("notas del pedido", max_length=500, blank=True)
    status = models.CharField(
        "estado",
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    subtotal = models.DecimalField("subtotal (CLP)", max_digits=10, decimal_places=0, default=0)
    delivery_fee = models.DecimalField(
        "costo de delivery (CLP)", max_digits=8, decimal_places=0, default=0
    )
    total = models.DecimalField("total (CLP)", max_digits=10, decimal_places=0, default=0)
    created_at = models.DateTimeField("creado", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="order_status_created_idx")]

    def __str__(self):
        return f"Pedido {self.code} - {self.customer_name}"

    @property
    def code(self) -> str:
        return f"{self.pk:04d}"

    @property
    def display_code(self) -> str:
        return f"#{self.code}"

    @property
    def total_clp(self) -> str:
        return format_clp(self.total)

    @property
    def subtotal_clp(self) -> str:
        return format_clp(self.subtotal)

    @property
    def delivery_fee_clp(self) -> str:
        return format_clp(self.delivery_fee)

    @property
    def map_url(self) -> str:
        """Enlace de Google Maps: coordenadas del pin, enlace pegado o dirección."""
        if self.latitude is not None and self.longitude is not None:
            return (
                "https://www.google.com/maps/search/?api=1&query="
                f"{self.latitude},{self.longitude}"
            )
        if self.location_url:
            return self.location_url
        if self.address:
            return "https://www.google.com/maps/search/?api=1&query=" + quote(self.address)
        return ""

    @property
    def has_custom_location(self) -> bool:
        return bool(self.location_url or (self.latitude is not None and self.longitude is not None))

    @property
    def is_webpay(self) -> bool:
        return self.payment_method == self.PaymentMethod.WEBPAY

    @property
    def is_mercado_pago(self) -> bool:
        return self.payment_method == self.PaymentMethod.MERCADO_PAGO

    @property
    def is_on_site(self) -> bool:
        return self.payment_method == self.PaymentMethod.ON_SITE

    @property
    def amount_to_collect(self) -> Decimal:
        """Monto que el repartidor debe cobrar al entregar (solo pago en el lugar)."""
        if self.is_on_site:
            return self.total
        return Decimal("0")

    @property
    def amount_to_collect_clp(self) -> str:
        return format_clp(self.amount_to_collect)

    @property
    def is_paid(self) -> bool:
        return self.payment_status == self.PaymentStatus.PAID

    @property
    def is_final(self) -> bool:
        return self.status in {self.Status.DELIVERED, self.Status.CANCELLED}

    @property
    def can_cancel(self) -> bool:
        return self.status in {self.Status.PENDING, self.Status.PREPARING}

    @property
    def next_status(self):
        transitions = {
            self.Status.PENDING: self.Status.PREPARING,
            self.Status.PREPARING: self.Status.READY,
            self.Status.READY: self.Status.DELIVERED,
        }
        return transitions.get(self.status)

    @property
    def next_action_label(self) -> str:
        labels = {
            self.Status.PENDING: "Empezar preparación",
            self.Status.PREPARING: "Marcar como listo",
            self.Status.READY: "Marcar como entregado",
        }
        return labels.get(self.status, "")

    @property
    def progress_step(self) -> int:
        """Paso alcanzado en la línea de tiempo: 1 recibido, 2 preparando, 3 listo, 4 entregado."""
        steps = {
            self.Status.PENDING: 1,
            self.Status.PREPARING: 2,
            self.Status.READY: 3,
            self.Status.DELIVERED: 4,
            self.Status.CANCELLED: 0,
        }
        return steps.get(self.status, 1)

    @property
    def status_message(self) -> str:
        if self.status == self.Status.PENDING:
            return "Recibimos tu pedido y pronto empezaremos a prepararlo."
        if self.status == self.Status.PREPARING:
            return "¡Manos a la obra! Estamos preparando tu pedido."
        if self.status == self.Status.READY:
            if self.delivery_method == self.DeliveryMethod.DELIVERY:
                return "Tu pedido está listo y va en camino."
            return "Tu pedido está listo. ¡Te esperamos para retirarlo!"
        if self.status == self.Status.DELIVERED:
            return "¡Pedido entregado! Esperamos que lo disfrutes mucho."
        return "Este pedido fue cancelado. Si tienes dudas, escríbenos por WhatsApp."


class OrderItem(models.Model):
    """Línea de un pedido. Guarda una copia del nombre y precio del producto."""

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="pedido",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_items",
        verbose_name="producto",
    )
    product_name = models.CharField("nombre del producto", max_length=120)
    unit_price = models.DecimalField("precio unitario", max_digits=8, decimal_places=0)
    quantity = models.PositiveIntegerField("cantidad", default=1)
    notes = models.CharField("nota del cliente", max_length=200, blank=True)

    class Meta:
        verbose_name = "detalle del pedido"
        verbose_name_plural = "detalles del pedido"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name="orderitem_quantity_gte_1"),
            models.CheckConstraint(condition=Q(unit_price__gte=1), name="orderitem_price_positive"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity

    @property
    def line_total_clp(self) -> str:
        return format_clp(self.line_total)

    @property
    def unit_price_clp(self) -> str:
        return format_clp(self.unit_price)
