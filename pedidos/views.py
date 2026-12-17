"""Vistas públicas (menú, carrito, pedido) y panel privado de cocina."""
import json
import re
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import quote, urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, Count, IntegerField, Max, Prefetch, Sum, When
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import notifications, payments
from .cart import MAX_NOTE_LENGTH, MAX_QUANTITY, Cart
from .context_processors import LAST_ORDER_SESSION_KEY
from .forms import OrderForm
from .models import Category, Order, Product
from .receipts import build_order_receipt_pdf
from .services import create_order as create_order_service
from .utils import (
    build_courier_message,
    build_customer_courier_message,
    build_menu_share_message,
    build_order_whatsapp_message,
    build_whatsapp_url,
    format_clp,
    public_menu_url,
)

KITCHEN_FILTERS = ("activos", "pendiente", "preparando", "listo", "entregado", "cancelado")
KITCHEN_TABS = (
    ("activos", "Activos"),
    ("pendiente", "Pendientes"),
    ("preparando", "En preparación"),
    ("listo", "Listos"),
    ("entregado", "Entregados hoy"),
    ("cancelado", "Cancelados hoy"),
)
ACTIVE_STATUSES = (Order.Status.PENDING, Order.Status.PREPARING, Order.Status.READY)


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------
def staff_required(view_func):
    """Exige sesión iniciada y usuario staff; si no, redirige al login o devuelve 403."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_staff:
            raise PermissionDenied("Esta sección es solo para el equipo de cocina.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def _wants_json(request) -> bool:
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _json_error(message: str, status: int = 400, field: str = "__all__") -> JsonResponse:
    return JsonResponse({"ok": False, "errors": {field: [message]}}, status=status)


def _cart_payload(cart: Cart) -> dict:
    return {"ok": True, "cart": cart.to_json()}


def _parse_int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _attach_delivery_info(orders):
    """Agrega a cada pedido los mensajes y enlaces de WhatsApp para el reparto."""
    for order in orders:
        if order.delivery_method != Order.DeliveryMethod.DELIVERY:
            continue
        order.courier_message = build_courier_message(order, settings.BUSINESS_NAME)
        order.courier_wa_url = build_whatsapp_url(
            settings.COURIER_WHATSAPP, order.courier_message
        )
        customer_phone = re.sub(r"\D", "", order.customer_phone)
        order.customer_wa_url = build_whatsapp_url(
            customer_phone,
            build_customer_courier_message(order, settings.BUSINESS_NAME),
        )
        order.maps_url = order.map_url or (
            "https://www.google.com/maps/search/?api=1&query=" + quote(order.address)
        )
    return orders


# ---------------------------------------------------------------------------
# Tienda pública
# ---------------------------------------------------------------------------
def menu(request):
    """Menú con categorías, productos y estado inicial del carrito."""
    categories = list(
        Category.objects.filter(is_active=True).prefetch_related(
            Prefetch(
                "products",
                queryset=Product.objects.filter(is_active=True).order_by("order", "name"),
                to_attr="active_products",
            )
        )
    )
    categories = [category for category in categories if category.active_products]
    cart = Cart(request)
    menu_config = {
        "urls": {
            "cartAdd": reverse("cart_add"),
            "cartUpdate": reverse("cart_update"),
            "cartRemove": reverse("cart_remove"),
            "cartClear": reverse("cart_clear"),
            "createOrder": reverse("create_order"),
        },
        "maxQuantity": MAX_QUANTITY,
        "maxNoteLength": MAX_NOTE_LENGTH,
        "deliveryFee": settings.DELIVERY_FEE,
    }
    context = {
        "categories": categories,
        "cart_data": cart.to_json(),
        "menu_config": menu_config,
        "delivery_fee_display": format_clp(settings.DELIVERY_FEE),
        "prefill": request.session.get("checkout_prefill", {}),
        "total_products": sum(len(category.active_products) for category in categories),
    }
    return render(request, "pedidos/menu.html", context)


@require_POST
def cart_add(request):
    """Agrega un producto al carrito (JSON para la interfaz, redirect como respaldo)."""
    product_id = _parse_int(request.POST.get("product_id"))
    if product_id is None:
        return _json_error("Producto no válido.", field="product_id")

    product = (
        Product.objects.select_related("category")
        .filter(pk=product_id, is_active=True, category__is_active=True)
        .first()
    )
    if product is None:
        return _json_error("Este producto ya no está disponible.", status=404, field="product_id")

    quantity = _parse_int(request.POST.get("quantity"), 1)
    if quantity is None or quantity < 1:
        return _json_error("La cantidad mínima es 1.", field="quantity")
    quantity = min(quantity, MAX_QUANTITY)
    notes = request.POST.get("notes") if "notes" in request.POST else None

    cart = Cart(request)
    if not cart.add(product, quantity, notes):
        return _json_error("Alcanzaste el máximo de productos diferentes en un pedido.")
    if _wants_json(request):
        return JsonResponse(_cart_payload(cart))
    messages.success(request, f"Agregamos {product.name} a tu pedido.")
    return redirect(reverse("menu") + "#menu")


@require_POST
def cart_update(request):
    """Cambia la cantidad y/o la nota de una línea. Cantidad 0 elimina el producto."""
    product_id = _parse_int(request.POST.get("product_id"))
    if product_id is None:
        return _json_error("Producto no válido.", field="product_id")
    quantity = _parse_int(request.POST.get("quantity"))
    if quantity is None or quantity < 0:
        return _json_error("Cantidad no válida.", field="quantity")
    quantity = min(quantity, MAX_QUANTITY)
    notes = request.POST.get("notes") if "notes" in request.POST else None

    cart = Cart(request)
    if not cart.update(product_id, quantity, notes):
        return _json_error("Ese producto ya no está en tu pedido.", status=404, field="product_id")
    if _wants_json(request):
        return JsonResponse(_cart_payload(cart))
    return redirect(reverse("menu") + "#menu")


@require_POST
def cart_remove(request):
    product_id = _parse_int(request.POST.get("product_id"))
    if product_id is None:
        return _json_error("Producto no válido.", field="product_id")
    cart = Cart(request)
    cart.remove(product_id)
    if _wants_json(request):
        return JsonResponse(_cart_payload(cart))
    return redirect(reverse("menu") + "#menu")


@require_POST
def cart_clear(request):
    Cart(request).clear()
    if _wants_json(request):
        return JsonResponse(_cart_payload(Cart(request)))
    messages.info(request, "Vaciaste tu pedido.")
    return redirect(reverse("menu") + "#menu")


@require_POST
def create_order(request):
    """Valida los datos del cliente, crea el pedido y redirige a la confirmación."""
    cart = Cart(request)
    wants_json = _wants_json(request)
    form = OrderForm(request.POST)

    if not form.is_valid():
        if wants_json:
            return JsonResponse({"ok": False, "errors": form.errors_flat()}, status=400)
        for field_errors in form.errors.values():
            for error in field_errors:
                messages.error(request, error)
        return redirect(reverse("menu") + "?carrito=1#checkout")

    try:
        order = create_order_service(cart, form.cleaned_data)
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
        if wants_json:
            return JsonResponse({"ok": False, "errors": {"__all__": [message]}}, status=400)
        messages.error(request, message)
        return redirect(reverse("menu") + "#menu")

    # Guardamos los datos (no sensibles) para prellenar el próximo pedido.
    request.session["checkout_prefill"] = {
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "delivery_method": order.delivery_method,
        "address": order.address,
        "location_url": order.location_url,
        "payment_method": order.payment_method,
    }
    request.session[LAST_ORDER_SESSION_KEY] = str(order.token)
    notifications.notify_order_whatsapp(order)
    if order.is_mercado_pago:
        redirect_url = reverse("mercado_pago_start", kwargs={"token": order.token})
    else:
        redirect_url = reverse("order_success", kwargs={"token": order.token})
    if wants_json:
        return JsonResponse({"ok": True, "order_code": order.code, "redirect_url": redirect_url})
    return redirect(redirect_url)


def order_success(request, token):
    """Confirmación pública del pedido, accesible solo con el token del pedido."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    request.session[LAST_ORDER_SESSION_KEY] = str(order.token)
    wa_link = ""
    if settings.BUSINESS_WHATSAPP:
        wa_link = build_whatsapp_url(
            settings.BUSINESS_WHATSAPP,
            build_order_whatsapp_message(order, settings.BUSINESS_NAME),
        )
    payment_notice = ""
    payment_notice_type = "info"
    pago = request.GET.get("pago")
    if pago == "ok":
        payment_notice = "¡Pago con Mercado Pago confirmado! Ya estamos viendo tu pedido."
        payment_notice_type = "success"
    elif pago == "cancelado":
        payment_notice = "El pago con Mercado Pago fue cancelado. Puedes intentarlo nuevamente cuando quieras."
        payment_notice_type = "warning"
    elif pago == "rechazado":
        payment_notice = "Mercado Pago rechazó el pago. Revisa tu tarjeta o intenta con otro medio."
        payment_notice_type = "error"
    elif pago == "pendiente":
        payment_notice = "Tu pago está pendiente de confirmación. Te avisaremos apenas Mercado Pago lo apruebe."
        payment_notice_type = "info"
    elif pago == "error":
        payment_notice = "No pudimos confirmar el pago con Mercado Pago. Inténtalo nuevamente."
        payment_notice_type = "error"
    elif pago == "config":
        payment_notice = (
            "Para pagar con Mercado Pago el sitio debe tener una dirección pública HTTPS. "
            "Configura PUBLIC_BASE_URL (por ejemplo con un túnel) e inténtalo de nuevo."
        )
        payment_notice_type = "error"
    mercado_pago_start_url = ""
    if order.is_mercado_pago and not order.is_paid:
        mercado_pago_start_url = reverse("mercado_pago_start", kwargs={"token": order.token})
    return render(
        request,
        "pedidos/order_success.html",
        {
            "order": order,
            "map_url": order.map_url,
            "wa_link": wa_link,
            "mercado_pago_start_url": mercado_pago_start_url,
            "mercado_pago_demo": not payments.mercado_pago_configured(),
            "payment_notice": payment_notice,
            "payment_notice_type": payment_notice_type,
        },
    )


def order_receipt(request, token):
    """Descarga el comprobante del pedido en PDF."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items__product"), token=token
    )
    pdf = build_order_receipt_pdf(order, settings.BUSINESS_NAME)
    filename = f"comprobante-{settings.BUSINESS_NAME.lower().replace(' ', '-')}-{order.code}.pdf"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Content-Length"] = str(len(pdf))
    return response


# ---------------------------------------------------------------------------
# Pago con Mercado Pago (Checkout Pro) + simulador local
# ---------------------------------------------------------------------------
def _public_url(request, path: str) -> str:
    """URL absoluta respetando PUBLIC_BASE_URL cuando está configurado."""
    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    if base:
        return f"{base}{path}"
    return request.build_absolute_uri(path)


def _as_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _apply_mercado_pago_order(order: Order, mp_order: dict) -> str:
    """Actualiza el pedido según una order verificada de Mercado Pago.

    En la API de Orders un pago aprobado tiene ``status == "processed"`` y
    ``status_detail == "accredited"``. Devuelve ``ok``, ``rechazado``,
    ``cancelado``, ``pendiente`` o ``error``.
    """
    status = str(mp_order.get("status") or "").lower()
    status_detail = str(mp_order.get("status_detail") or "").lower()
    order_id = str(mp_order.get("id") or "")[:80]
    external_reference = mp_order.get("external_reference")
    if external_reference and str(external_reference) != str(order.token):
        return "error"
    amount = _as_decimal(mp_order.get("total_amount"))
    if amount is None or amount != order.total:
        return "error"
    currency = mp_order.get("currency") or mp_order.get("currency_id")
    if currency and str(currency).upper() != "CLP":
        return "error"

    transactions = mp_order.get("transactions")
    payments_list = transactions.get("payments") if isinstance(transactions, dict) else None
    payment_ref = ""
    if isinstance(payments_list, list) and payments_list:
        first_payment = payments_list[0] if isinstance(payments_list[0], dict) else {}
        reference = first_payment.get("reference")
        if isinstance(reference, dict):
            payment_ref = str(reference.get("id") or "")
        payment_ref = payment_ref or str(first_payment.get("id") or "")

    if status == "processed":
        if not order.is_paid:
            order.payment_status = Order.PaymentStatus.PAID
            order.payment_reference = (payment_ref or order_id or "MERCADO-PAGO")[:80]
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
        return "ok"
    if status == "failed":
        if not order.is_paid:
            order.payment_status = Order.PaymentStatus.FAILED
            order.payment_reference = (payment_ref or status_detail or "PAGO-RECHAZADO")[:80]
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
        return "rechazado"
    if status == "canceled":
        if not order.is_paid:
            order.payment_status = Order.PaymentStatus.FAILED
            order.payment_reference = (payment_ref or "PAGO-CANCELADO")[:80]
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
        return "cancelado"
    if status == "refunded":
        if not order.is_paid:
            order.payment_status = Order.PaymentStatus.FAILED
            order.payment_reference = (payment_ref or "PAGO-REEMBOLSADO")[:80]
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
        return "rechazado"
    return "pendiente"


def mercado_pago_start(request, token):
    """Crea la order de Checkout Pro y redirige a Mercado Pago o al simulador."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    if not order.is_mercado_pago or order.is_paid:
        return redirect("order_success", token=order.token)
    if not payments.mercado_pago_configured():
        return redirect("mercado_pago_demo", token=order.token)

    return_url = _public_url(
        request, reverse("mercado_pago_return", kwargs={"token": order.token})
    )
    if not return_url.startswith("https://"):
        return redirect(reverse("order_success", kwargs={"token": order.token}) + "?pago=config")
    try:
        mp_order = payments.create_checkout_order(order, return_url)
        redirect_url = payments.checkout_url(mp_order)
    except payments.MercadoPagoError as exc:
        messages.error(request, str(exc))
        return redirect(reverse("order_success", kwargs={"token": order.token}) + "?pago=error")

    order.payment_order_id = str(mp_order.get("id") or "")[:120]
    order.payment_status = Order.PaymentStatus.PENDING
    order.save(update_fields=["payment_order_id", "payment_status", "updated_at"])
    return redirect(redirect_url)


@csrf_exempt
def mercado_pago_return(request, token):
    """Retorno desde Mercado Pago: consulta la order y actualiza el pedido."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    if not order.is_mercado_pago:
        return redirect("order_success", token=order.token)
    success_url = reverse("order_success", kwargs={"token": order.token})
    if order.is_paid:
        return redirect(success_url + "?pago=ok")

    order_id = request.GET.get("order_id") or order.payment_order_id
    status_param = (
        request.GET.get("status") or request.GET.get("collection_status") or ""
    ).lower()
    if not order_id:
        if status_param in {"rejected", "failure"}:
            order.payment_status = Order.PaymentStatus.FAILED
            order.payment_reference = "PAGO-RECHAZADO"
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
            return redirect(success_url + "?pago=rechazado")
        if status_param in {"cancelled", "cancelled_by_user"}:
            order.payment_status = Order.PaymentStatus.FAILED
            order.payment_reference = "PAGO-CANCELADO"
            order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
            return redirect(success_url + "?pago=cancelado")
        return redirect(success_url + "?pago=pendiente")

    try:
        mp_order = payments.get_order(order_id)
    except payments.MercadoPagoError:
        return redirect(success_url + "?pago=error")
    result = _apply_mercado_pago_order(order, mp_order)
    return redirect(success_url + f"?pago={result}")


@csrf_exempt
@require_POST
def mercado_pago_webhook(request):
    """Notificación servidor-a-servidor de Mercado Pago (IPN/Webhooks)."""
    data_id = request.GET.get("data.id") or request.GET.get("id") or ""
    topic = (request.GET.get("type") or request.GET.get("topic") or "").lower()
    if not data_id:
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            body = {}
        if isinstance(body, dict):
            data = body.get("data") if isinstance(body.get("data"), dict) else {}
            data_id = str(data.get("id") or body.get("id") or "")
            topic = str(body.get("type") or body.get("topic") or topic or "").lower()
    if not data_id:
        return HttpResponse("OK")
    if topic and topic not in {"order", "orders"}:
        return HttpResponse("OK")
    if not payments.verify_webhook_signature(request, str(data_id)):
        return HttpResponse("Firma inválida", status=403)
    try:
        mp_order = payments.get_order(data_id)
    except payments.MercadoPagoError:
        return HttpResponse("Error consultando la order", status=500)

    external_reference = mp_order.get("external_reference")
    order = None
    if external_reference:
        try:
            order = Order.objects.filter(token=str(external_reference)).first()
        except (ValidationError, ValueError):
            order = None
    if order is None:
        order = Order.objects.filter(payment_order_id=str(data_id)).first()
    if order is None or not order.is_mercado_pago:
        return HttpResponse("OK")
    _apply_mercado_pago_order(order, mp_order)
    return HttpResponse("OK")


def mercado_pago_demo(request, token):
    """Simulador local de Mercado Pago para probar sin credenciales reales."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    if not order.is_mercado_pago or order.is_paid:
        return redirect("order_success", token=order.token)
    if payments.mercado_pago_configured():
        return redirect("mercado_pago_start", token=order.token)
    return render(request, "pedidos/mercado_pago_demo.html", {"order": order})


@require_POST
def mercado_pago_demo_confirm(request, token):
    """Confirma o cancela el pago simulado (solo sin credenciales reales)."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    if not order.is_mercado_pago:
        return redirect("order_success", token=order.token)
    if payments.mercado_pago_configured():
        return redirect("mercado_pago_start", token=order.token)
    if request.POST.get("action") == "pay":
        order.payment_status = Order.PaymentStatus.PAID
        order.payment_reference = f"DEMO-{order.code}"
        order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
        messages.success(request, "Pago simulado con Mercado Pago confirmado.")
        return redirect(reverse("order_success", kwargs={"token": order.token}) + "?pago=ok")
    order.payment_status = Order.PaymentStatus.FAILED
    order.payment_reference = "DEMO-CANCELADO"
    order.save(update_fields=["payment_status", "payment_reference", "updated_at"])
    messages.warning(request, "Pago simulado cancelado.")
    return redirect(reverse("order_success", kwargs={"token": order.token}) + "?pago=cancelado")


def order_status(request, token):
    """Estado actual del pedido para la línea de tiempo en vivo (JSON público por token)."""
    order = get_object_or_404(Order, token=token)
    return JsonResponse(
        {
            "status": order.status,
            "status_label": order.get_status_display(),
            "progress_step": order.progress_step,
            "status_message": order.status_message,
            "is_final": order.is_final,
            "updated_at": order.updated_at.isoformat(),
        }
    )


# ---------------------------------------------------------------------------
# Panel de cocina (solo staff)
# ---------------------------------------------------------------------------
@staff_required
def kitchen_panel(request):
    filter_key = request.GET.get("estado", "activos")
    if filter_key not in KITCHEN_FILTERS:
        filter_key = "activos"

    today = timezone.localdate()
    base = Order.objects.prefetch_related("items__product")

    if filter_key == "activos":
        orders = (
            base.filter(status__in=ACTIVE_STATUSES)
            .annotate(
                _priority=Case(
                    When(status=Order.Status.PENDING, then=0),
                    When(status=Order.Status.PREPARING, then=1),
                    default=2,
                    output_field=IntegerField(),
                )
            )
            .order_by("_priority", "created_at")
        )
    elif filter_key in (Order.Status.DELIVERED, Order.Status.CANCELLED):
        orders = base.filter(status=filter_key, created_at__date=today).order_by("-created_at")
    else:
        orders = base.filter(status=filter_key).order_by("created_at")

    grouped = (
        Order.objects.filter(status__in=ACTIVE_STATUSES)
        .values("status")
        .annotate(total=Count("id"))
    )
    active_counts = {row["status"]: row["total"] for row in grouped}
    today_orders = Order.objects.filter(created_at__date=today)
    delivered_today = today_orders.filter(status=Order.Status.DELIVERED).count()
    cancelled_today = today_orders.filter(status=Order.Status.CANCELLED).count()
    sales_today = (
        today_orders.exclude(status=Order.Status.CANCELLED).aggregate(total=Sum("total"))["total"]
        or 0
    )

    tab_counts = {
        "activos": sum(active_counts.values()),
        "pendiente": active_counts.get(Order.Status.PENDING, 0),
        "preparando": active_counts.get(Order.Status.PREPARING, 0),
        "listo": active_counts.get(Order.Status.READY, 0),
        "entregado": delivered_today,
        "cancelado": cancelled_today,
    }
    tabs = [
        {
            "key": key,
            "label": label,
            "count": tab_counts.get(key, 0),
            "active": key == filter_key,
        }
        for key, label in KITCHEN_TABS
    ]

    orders = _attach_delivery_info(list(orders))
    latest = Order.objects.aggregate(latest=Max("updated_at"))["latest"]
    context = {
        "orders": orders,
        "tabs": tabs,
        "filter_key": filter_key,
        "active_count": tab_counts["activos"],
        "pending_count": active_counts.get(Order.Status.PENDING, 0),
        "preparing_count": active_counts.get(Order.Status.PREPARING, 0),
        "ready_count": active_counts.get(Order.Status.READY, 0),
        "sales_today_clp": format_clp(sales_today),
        "sales_today_orders": today_orders.exclude(status=Order.Status.CANCELLED).count(),
        "latest_iso": latest.isoformat() if latest else "",
        "today": today,
    }
    return render(request, "pedidos/kitchen_panel.html", context)


@require_POST
@staff_required
def kitchen_order_action(request):
    """Avanza el estado de un pedido o lo cancela."""
    order_pk = _parse_int(request.POST.get("order_id"))
    if order_pk is None:
        raise Http404("Pedido no encontrado.")
    order = get_object_or_404(Order, pk=order_pk)

    filter_key = request.POST.get("volver", "activos")
    if filter_key not in KITCHEN_FILTERS:
        filter_key = "activos"

    action = request.POST.get("action")
    if action == "advance":
        next_status = order.next_status
        if next_status:
            order.status = next_status
            order.save(update_fields=["status", "updated_at"])
            messages.success(
                request,
                f"Pedido {order.display_code}: ahora está en «{order.get_status_display()}».",
            )
        else:
            messages.info(
                request,
                f"El pedido {order.display_code} ya está «{order.get_status_display()}».",
            )
    elif action == "cancel":
        if order.can_cancel:
            order.status = Order.Status.CANCELLED
            order.save(update_fields=["status", "updated_at"])
            messages.warning(request, f"Pedido {order.display_code} cancelado.")
        else:
            messages.error(
                request,
                f"El pedido {order.display_code} ya está «{order.get_status_display()}» "
                "y no se puede cancelar.",
            )
    else:
        messages.error(request, "Acción no válida.")

    if request.POST.get("origen") == "reparto":
        return redirect("reparto_panel")
    return redirect(f"{reverse('cocina_panel')}?estado={filter_key}")


@staff_required
def kitchen_updates(request):
    """Endpoint liviano para que el panel detecte pedidos nuevos o cambios de estado."""
    latest = Order.objects.aggregate(latest=Max("updated_at"))["latest"]
    grouped = (
        Order.objects.filter(status__in=ACTIVE_STATUSES)
        .values("status")
        .annotate(total=Count("id"))
    )
    counts = {row["status"]: row["total"] for row in grouped}
    return JsonResponse(
        {
            "latest": latest.isoformat() if latest else "",
            "active_count": sum(counts.values()),
            "pending_count": counts.get(Order.Status.PENDING, 0),
        }
    )


@staff_required
def kitchen_link(request):
    """Enlace público del menú listo para compartir por WhatsApp."""
    menu_url = public_menu_url(request)
    share_message = build_menu_share_message(menu_url, settings.BUSINESS_NAME)
    menu_host = urlparse(menu_url).hostname or ""
    menu_url_is_local = menu_host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
    context = {
        "menu_url": menu_url,
        "menu_url_is_local": menu_url_is_local,
        "share_message": share_message,
        "whatsapp_share_url": build_whatsapp_url("", share_message),
        "business_whatsapp_url": (
            f"https://wa.me/{settings.BUSINESS_WHATSAPP}" if settings.BUSINESS_WHATSAPP else ""
        ),
    }
    return render(request, "pedidos/kitchen_link.html", context)


# ---------------------------------------------------------------------------
# Panel del repartidor (solo staff): alertas al celular y datos del delivery
# ---------------------------------------------------------------------------
def _courier_orders_queryset():
    return (
        Order.objects.filter(
            delivery_method=Order.DeliveryMethod.DELIVERY, status__in=ACTIVE_STATUSES
        )
        .prefetch_related("items__product")
        .annotate(
            _priority=Case(
                When(status=Order.Status.READY, then=0),
                When(status=Order.Status.PREPARING, then=1),
                default=2,
                output_field=IntegerField(),
            )
        )
        .order_by("_priority", "created_at")
    )


@staff_required
def courier_panel(request):
    """Vista móvil para el repartidor: pedidos activos, direcciones y cobros."""
    active_orders = _attach_delivery_info(list(_courier_orders_queryset()))
    today = timezone.localdate()
    delivered_today = _attach_delivery_info(
        list(
            Order.objects.filter(
                delivery_method=Order.DeliveryMethod.DELIVERY,
                status=Order.Status.DELIVERED,
                created_at__date=today,
            )
            .prefetch_related("items__product")
            .order_by("-updated_at")
        )
    )
    latest = max((order.updated_at for order in active_orders), default=None)
    context = {
        "orders": active_orders,
        "delivered_today": delivered_today,
        "ready_count": sum(
            1 for order in active_orders if order.status == Order.Status.READY
        ),
        "updates_url": reverse("reparto_updates"),
        "latest_iso": latest.isoformat() if latest else "",
    }
    return render(request, "pedidos/courier_panel.html", context)


@staff_required
def courier_updates(request):
    """Datos para las alertas al celular del repartidor (notificaciones + sonido)."""
    active_orders = _attach_delivery_info(list(_courier_orders_queryset()))
    payload = []
    for order in active_orders:
        payload.append(
            {
                "id": order.pk,
                "code": order.code,
                "display_code": order.display_code,
                "status": order.status,
                "status_label": order.get_status_display(),
                "is_ready": order.status == Order.Status.READY,
                "address": order.address,
                "customer_name": order.customer_name,
                "customer_phone": order.customer_phone,
                "items": [
                    {
                        "name": item.product_name,
                        "quantity": item.quantity,
                        "notes": item.notes,
                    }
                    for item in order.items.all()
                ],
                "notes": order.notes,
                "total_clp": order.total_clp,
                "payment_method": order.get_payment_method_display(),
                "is_on_site": order.is_on_site,
                "amount_to_collect_clp": order.amount_to_collect_clp,
                "payment_status": order.get_payment_status_display(),
                "courier_wa_url": order.courier_wa_url,
                "customer_wa_url": order.customer_wa_url,
                "maps_url": order.maps_url,
                "has_custom_location": order.has_custom_location,
                "updated_at": order.updated_at.isoformat(),
            }
        )
    latest = max((order.updated_at for order in active_orders), default=None)
    return JsonResponse(
        {
            "orders": payload,
            "ready_count": sum(1 for order in active_orders if order.status == Order.Status.READY),
            "latest": latest.isoformat() if latest else "",
        }
    )
