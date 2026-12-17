"""Pruebas del menú, carrito, checkout, seguimiento y panel de cocina."""
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from . import payments
from .cart import CART_SESSION_KEY, MAX_QUANTITY
from .models import Category, Order, OrderItem, Product
from .utils import build_whatsapp_url, format_clp

User = get_user_model()


@override_settings(
    WHATSAPP_CLOUD_TOKEN="",
    WHATSAPP_PHONE_NUMBER_ID="",
    MERCADO_PAGO_ACCESS_TOKEN="",
    MERCADO_PAGO_WEBHOOK_SECRET="",
)
class MenuBaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(
            name="Categoría de prueba",
            slug="categoria-prueba",
            icon="🍔",
            tagline="Rica y rápida",
            order=99,
        )
        cls.hamburger = Product.objects.create(
            category=cls.category,
            name="Hamburguesa de prueba",
            description="Con queso y tocino.",
            price=Decimal("5990"),
            emoji="🍔",
            is_featured=True,
        )
        cls.drink = Product.objects.create(
            category=cls.category,
            name="Bebida de prueba",
            description="Lata fría.",
            price=Decimal("1500"),
            emoji="🥤",
        )
        cls.inactive = Product.objects.create(
            category=cls.category,
            name="Producto inactivo",
            description="No debe mostrarse.",
            price=Decimal("1000"),
            is_active=False,
        )

    def add_to_cart(self, product, quantity=1, notes="", ajax=True):
        headers = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"} if ajax else {}
        data = {"product_id": product.pk, "quantity": quantity}
        if notes:
            data["notes"] = notes
        return self.client.post(reverse("cart_add"), data, **headers)

    def valid_order_data(self, **overrides):
        data = {
            "customer_name": "Camila Rojas",
            "customer_phone": "+56 9 1234 5678",
            "delivery_method": "delivery",
            "address": "Av. Siempre Viva 123, Ñuñoa",
            "payment_method": "en_lugar",
            "notes": "Tocar el timbre.",
        }
        data.update(overrides)
        return data

    def create_order_in_db(self, status=Order.Status.PENDING):
        order = Order.objects.create(
            customer_name="Pedro Solís",
            customer_phone="+56 9 5555 0000",
            delivery_method=Order.DeliveryMethod.DELIVERY,
            address="Calle Falsa 456",
            payment_method=Order.PaymentMethod.ON_SITE,
            status=status,
            total=Decimal("11980"),
        )
        OrderItem.objects.create(
            order=order,
            product=self.hamburger,
            product_name=self.hamburger.name,
            unit_price=self.hamburger.price,
            quantity=2,
        )
        return order


class UtilsAndModelTests(MenuBaseTestCase):
    def test_format_clp(self):
        self.assertEqual(format_clp(5990), "$5.990")
        self.assertEqual(format_clp(Decimal("11990")), "$11.990")
        self.assertEqual(format_clp(0), "$0")

    def test_whatsapp_url_encodes_message(self):
        url = build_whatsapp_url("56912345678", "Hola mundo & más")
        self.assertTrue(url.startswith("https://wa.me/56912345678?text="))
        self.assertIn("Hola%20mundo%20%26%20m%C3%A1s", url)

    def test_order_properties_and_transitions(self):
        order = self.create_order_in_db()
        self.assertEqual(order.total_clp, "$11.980")
        self.assertEqual(order.next_status, Order.Status.PREPARING)
        self.assertEqual(order.progress_step, 1)
        self.assertTrue(order.can_cancel)

        order.status = Order.Status.PREPARING
        self.assertEqual(order.next_status, Order.Status.READY)
        self.assertEqual(order.progress_step, 2)

        order.status = Order.Status.READY
        self.assertEqual(order.next_status, Order.Status.DELIVERED)
        self.assertEqual(order.progress_step, 3)
        self.assertFalse(order.can_cancel)

        order.status = Order.Status.DELIVERED
        self.assertIsNone(order.next_status)
        self.assertTrue(order.is_final)
        self.assertEqual(order.progress_step, 4)

    def test_order_code_is_padded(self):
        order = self.create_order_in_db()
        self.assertEqual(order.code, f"{order.pk:04d}")
        self.assertEqual(order.display_code, f"#{order.pk:04d}")


class MenuViewTests(MenuBaseTestCase):
    def test_menu_lists_active_products_and_config(self):
        response = self.client.get(reverse("menu"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hamburguesa de prueba")
        self.assertContains(response, "Bebida de prueba")
        self.assertNotContains(response, "Producto inactivo")
        self.assertContains(response, "menu-config")
        self.assertContains(response, "cart-data")

    def test_menu_prefills_from_session(self):
        session = self.client.session
        session["checkout_prefill"] = {"customer_name": "Camila Rojas"}
        session.save()
        response = self.client.get(reverse("menu"))
        self.assertContains(response, 'value="Camila Rojas"')

    def test_menu_shows_view_order_button_for_last_order(self):
        token = "00000000-0000-0000-0000-000000000001"
        session = self.client.session
        session["pedidos_last_order_token"] = token
        session.save()
        response = self.client.get(reverse("menu"))
        self.assertContains(response, "Ver mi pedido")
        self.assertContains(response, reverse("order_success", kwargs={"token": token}))
        self.assertContains(response, "Acceso interno")
        self.assertContains(response, reverse("cocina_login"))


class CartViewTests(MenuBaseTestCase):
    def test_add_product_json(self):
        response = self.add_to_cart(self.hamburger, quantity=2, notes="Sin cebolla")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["cart"]["count"], 2)
        self.assertEqual(payload["cart"]["subtotal"], 11980)
        self.assertEqual(payload["cart"]["subtotal_display"], "$11.980")
        self.assertEqual(payload["cart"]["items"][0]["notes"], "Sin cebolla")

    def test_add_unknown_or_inactive_product_returns_404(self):
        response = self.add_to_cart(self.inactive)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.json()["ok"])

    def test_add_invalid_quantity_returns_400(self):
        response = self.add_to_cart(self.hamburger, quantity=0)
        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", response.json()["errors"])

    def test_add_clamps_quantity_to_maximum(self):
        response = self.add_to_cart(self.hamburger, quantity=MAX_QUANTITY + 15)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cart"]["items"][0]["qty"], MAX_QUANTITY)

    def test_add_without_ajax_redirects(self):
        response = self.add_to_cart(self.hamburger, ajax=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("menu"), response["Location"])

    def test_update_quantity_and_note(self):
        self.add_to_cart(self.hamburger)
        response = self.client.post(
            reverse("cart_update"),
            {"product_id": self.hamburger.pk, "quantity": 3, "notes": "Salsa aparte"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        item = response.json()["cart"]["items"][0]
        self.assertEqual(item["qty"], 3)
        self.assertEqual(item["notes"], "Salsa aparte")

        # Cantidad 0 elimina la línea.
        response = self.client.post(
            reverse("cart_update"),
            {"product_id": self.hamburger.pk, "quantity": 0},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.json()["cart"]["count"], 0)

    def test_update_missing_product_returns_404(self):
        response = self.client.post(
            reverse("cart_update"),
            {"product_id": 999999, "quantity": 1},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 404)

    def test_remove_and_clear(self):
        self.add_to_cart(self.hamburger)
        self.add_to_cart(self.drink)
        response = self.client.post(
            reverse("cart_remove"),
            {"product_id": self.hamburger.pk},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cart"]["count"], 1)

        response = self.client.post(
            reverse("cart_clear"),
            {},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cart"]["count"], 0)
        self.assertNotIn(CART_SESSION_KEY, self.client.session)

    def test_cart_discards_products_that_went_inactive(self):
        self.add_to_cart(self.hamburger)
        Product.objects.filter(pk=self.hamburger.pk).update(is_active=False)
        response = self.client.get(reverse("menu"))
        self.assertEqual(response.context["cart_data"]["count"], 0)


class CreateOrderTests(MenuBaseTestCase):
    def post_order(self, data, ajax=True):
        headers = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"} if ajax else {}
        return self.client.post(reverse("create_order"), data, **headers)

    def test_create_order_success(self):
        self.add_to_cart(self.hamburger, quantity=2, notes="Sin pepinillos")
        self.add_to_cart(self.drink, quantity=1)
        response = self.post_order(self.valid_order_data())
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertIn(reverse("order_success", kwargs={"token": Order.objects.get().token}), payload["redirect_url"])

        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal("13480"))
        self.assertEqual(order.delivery_fee, Decimal("2000"))
        self.assertEqual(order.total, Decimal("15480"))
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_method, Order.PaymentMethod.ON_SITE)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(order.amount_to_collect, Decimal("15480"))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.items.get(product=self.hamburger).notes, "Sin pepinillos")
        self.assertNotIn(CART_SESSION_KEY, self.client.session)

        # Los datos se recuerdan para el siguiente pedido.
        self.assertEqual(self.client.session["checkout_prefill"]["customer_name"], "Camila Rojas")
        self.assertEqual(self.client.session["pedidos_last_order_token"], str(order.token))

    def test_create_order_requires_address_for_delivery(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data(address=""))
        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertIn("address", payload["errors"])
        self.assertFalse(Order.objects.exists())

    def test_pickup_clears_address(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(
            self.valid_order_data(delivery_method="retiro", address="Dirección que no aplica")
        )
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.delivery_method, Order.DeliveryMethod.PICKUP)
        self.assertEqual(order.address, "")
        self.assertEqual(order.delivery_fee, Decimal("0"))
        self.assertEqual(order.total, Decimal("5990"))

    def test_mercado_pago_order_redirects_to_payment(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data(payment_method="mercadopago"))
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.payment_method, Order.PaymentMethod.MERCADO_PAGO)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertIn(
            reverse("mercado_pago_start", kwargs={"token": order.token}),
            response.json()["redirect_url"],
        )

    def test_mercado_pago_demo_flow_marks_order_paid(self):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        order = Order.objects.get()

        success_page = self.client.get(reverse("order_success", kwargs={"token": order.token}))
        self.assertContains(success_page, "Pagar")
        self.assertContains(success_page, "Mercado Pago")

        # Sin credenciales reales, Mercado Pago se redirige al simulador local.
        response = self.client.get(reverse("mercado_pago_start", kwargs={"token": order.token}))
        self.assertRedirects(
            response,
            reverse("mercado_pago_demo", kwargs={"token": order.token}),
            fetch_redirect_response=False,
        )

        response = self.client.post(
            reverse("mercado_pago_demo_confirm", kwargs={"token": order.token}),
            {"action": "pay"},
        )
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertTrue(order.payment_reference.startswith("DEMO-"))
        self.assertEqual(order.amount_to_collect, Decimal("0"))

    @override_settings(
        MERCADO_PAGO_ACCESS_TOKEN="TEST-token-de-prueba",
        MERCADO_PAGO_ENV="sandbox",
        PUBLIC_BASE_URL="https://monsterfood.test",
    )
    @mock.patch("pedidos.payments._call")
    def test_checkout_order_payload_uses_supported_item_fields(self, request_mock):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        order = Order.objects.get()
        request_mock.return_value = {
            "id": "ORDTSTPAYLOAD",
            "checkout_url": "https://www.mercadopago.cl/checkout/v1/redirect?order_id=ORDTSTPAYLOAD",
        }

        data = payments.create_checkout_order(
            order, "https://monsterfood.test/pago/mercadopago/retorno/"
        )

        self.assertEqual(data["id"], "ORDTSTPAYLOAD")
        method, path, payload = request_mock.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/v1/orders")
        self.assertEqual(payload["total_amount"], str(int(order.total)))
        self.assertEqual(set(payload["items"][0].keys()), {"title", "quantity", "unit_price"})
        self.assertEqual(payload["external_reference"], str(order.token))
        self.assertEqual(payload["config"]["online"]["auto_return"], "approved")

    @override_settings(
        MERCADO_PAGO_ACCESS_TOKEN="TEST-token-de-prueba",
        MERCADO_PAGO_ENV="sandbox",
        PUBLIC_BASE_URL="https://monsterfood.test",
    )
    @mock.patch("pedidos.views.payments.get_order")
    @mock.patch("pedidos.views.payments.create_checkout_order")
    def test_mercado_pago_real_flow(self, create_checkout_order_mock, get_order_mock):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        order = Order.objects.get()
        create_checkout_order_mock.return_value = {
            "id": "ORDTST123",
            "checkout_url": "https://www.mercadopago.cl/checkout/v1/redirect?order_id=ORDTST123",
        }

        response = self.client.get(reverse("mercado_pago_start", kwargs={"token": order.token}))
        self.assertEqual(response.status_code, 302)
        self.assertIn("www.mercadopago.cl", response["Location"])
        self.assertIn("order_id=ORDTST123", response["Location"])
        order.refresh_from_db()
        self.assertEqual(order.payment_order_id, "ORDTST123")

        get_order_mock.return_value = {
            "id": "ORDTST123",
            "status": "processed",
            "status_detail": "accredited",
            "total_amount": str(order.total),
            "currency": "CLP",
            "external_reference": str(order.token),
            "transactions": {
                "payments": [
                    {"id": "PAY01TEST", "status": "processed", "status_detail": "accredited"}
                ]
            },
        }
        response = self.client.get(
            reverse("mercado_pago_return", kwargs={"token": order.token})
            + "?order_id=ORDTST123&status=approved"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("pago=ok", response["Location"])
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(order.payment_reference, "PAY01TEST")

    @override_settings(
        MERCADO_PAGO_ACCESS_TOKEN="TEST-token-de-prueba",
    )
    @mock.patch("pedidos.views.payments.get_order")
    def test_mercado_pago_rejected_payment_is_marked_failed(self, get_order_mock):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        order = Order.objects.get()
        order.payment_order_id = "ORDTSTREJ"
        order.save(update_fields=["payment_order_id"])
        get_order_mock.return_value = {
            "id": "ORDTSTREJ",
            "status": "failed",
            "status_detail": "rejected_by_issuer",
            "total_amount": str(order.total),
            "currency": "CLP",
            "external_reference": str(order.token),
        }
        response = self.client.get(
            reverse("mercado_pago_return", kwargs={"token": order.token})
            + "?order_id=ORDTSTREJ&status=rejected"
        )
        self.assertIn("pago=rechazado", response["Location"])
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)

    @override_settings(
        MERCADO_PAGO_ACCESS_TOKEN="TEST-token-de-prueba",
    )
    @mock.patch("pedidos.views.payments.get_order")
    def test_mercado_pago_webhook_marks_order_paid(self, get_order_mock):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        order = Order.objects.get()
        order.payment_order_id = "ORDTST555"
        order.save(update_fields=["payment_order_id"])
        get_order_mock.return_value = {
            "id": "ORDTST555",
            "status": "processed",
            "status_detail": "accredited",
            "total_amount": str(order.total),
            "currency": "CLP",
            "external_reference": str(order.token),
            "transactions": {
                "payments": [
                    {"id": "PAY01WEBHOOK", "status": "processed", "status_detail": "accredited"}
                ]
            },
        }
        response = self.client.post(
            reverse("mercado_pago_webhook") + "?data.id=ORDTST555&type=order",
            data=json.dumps(
                {"action": "order.processed", "data": {"id": "ORDTST555"}, "type": "order"}
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(order.payment_reference, "PAY01WEBHOOK")

    @override_settings(
        MERCADO_PAGO_ACCESS_TOKEN="TEST-token-de-prueba",
        MERCADO_PAGO_WEBHOOK_SECRET="secreto-webhook",
    )
    @mock.patch("pedidos.views.payments.get_order")
    def test_mercado_pago_webhook_rejects_missing_signature(self, get_order_mock):
        self.add_to_cart(self.hamburger)
        self.post_order(self.valid_order_data(payment_method="mercadopago"))
        response = self.client.post(
            reverse("mercado_pago_webhook") + "?data.id=ORDTST555&type=order",
            data=json.dumps({"data": {"id": "ORDTST555"}, "type": "order"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        get_order_mock.assert_not_called()

    def test_invalid_phone_is_rejected(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data(customer_phone="123"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("customer_phone", response.json()["errors"])

    def test_empty_cart_is_rejected(self):
        response = self.post_order(self.valid_order_data())
        self.assertEqual(response.status_code, 400)
        self.assertIn("__all__", response.json()["errors"])

    def test_non_ajax_order_redirects_to_success(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data(), ajax=False)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(response["Location"], reverse("order_success", kwargs={"token": order.token}))

    def test_order_saves_google_maps_location(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(
            self.valid_order_data(
                location_url="https://maps.app.goo.gl/abc123",
                latitude="-33.448900",
                longitude="-70.669300",
            )
        )
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.location_url, "https://maps.app.goo.gl/abc123")
        self.assertEqual(order.latitude, Decimal("-33.448900"))
        self.assertEqual(order.longitude, Decimal("-70.669300"))
        self.assertIn("-33.448900,-70.669300", order.map_url)
        self.assertTrue(order.has_custom_location)
        self.assertEqual(self.client.session["checkout_prefill"]["location_url"], "https://maps.app.goo.gl/abc123")

    def test_order_uses_location_link_when_no_coordinates(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(
            self.valid_order_data(location_url="https://www.google.com/maps/place/-33.45,-70.66")
        )
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.map_url, "https://www.google.com/maps/place/-33.45,-70.66")
        self.assertIsNone(order.latitude)
        self.assertIsNone(order.longitude)

    def test_invalid_location_link_is_rejected(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data(location_url="https://example.com/ubicacion"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_url", response.json()["errors"])
        self.assertFalse(Order.objects.exists())

    def test_pickup_clears_location_fields(self):
        self.add_to_cart(self.hamburger)
        response = self.post_order(
            self.valid_order_data(
                delivery_method="retiro",
                location_url="https://maps.app.goo.gl/abc123",
                latitude="-33.448900",
                longitude="-70.669300",
            )
        )
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.location_url, "")
        self.assertIsNone(order.latitude)
        self.assertIsNone(order.longitude)
        self.assertFalse(order.has_custom_location)

    @override_settings(
        ORDER_ALERT_WHATSAPP="56911112222",
        WHATSAPP_CLOUD_TOKEN="token-de-prueba",
        WHATSAPP_PHONE_NUMBER_ID="123456789",
    )
    @mock.patch("pedidos.notifications.urlopen")
    def test_new_order_sends_automatic_whatsapp_to_fixed_number(self, urlopen_mock):
        fake_response = mock.MagicMock()
        fake_response.status = 200
        fake_response.__enter__.return_value = fake_response
        fake_response.__exit__.return_value = False
        urlopen_mock.return_value = fake_response

        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data())
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertTrue(order.whatsapp_notified)
        self.assertEqual(urlopen_mock.call_count, 1)
        request = urlopen_mock.call_args.args[0]
        self.assertIn("/123456789/messages", request.full_url)
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["messaging_product"], "whatsapp")
        self.assertEqual(payload["to"], "56911112222")
        self.assertIn("Pedido", payload["text"]["body"])

    @override_settings(WHATSAPP_CLOUD_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="")
    @mock.patch("pedidos.notifications.urlopen")
    def test_no_automatic_whatsapp_without_cloud_credentials(self, urlopen_mock):
        self.add_to_cart(self.hamburger)
        response = self.post_order(self.valid_order_data())
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertFalse(order.whatsapp_notified)
        urlopen_mock.assert_not_called()


@override_settings(
    BUSINESS_NAME="Cocina Chef",
    BUSINESS_WHATSAPP="56912345678",
    BUSINESS_HOURS="Todos los días",
)
class OrderSuccessTests(MenuBaseTestCase):
    def make_order(self):
        self.add_to_cart(self.hamburger, quantity=1)
        self.client.post(reverse("create_order"), self.valid_order_data(), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        return Order.objects.get()

    def test_success_page_shows_order_and_whatsapp_link(self):
        order = self.make_order()
        response = self.client.get(reverse("order_success", kwargs={"token": order.token}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hamburguesa de prueba")
        self.assertContains(response, "Camila Rojas")
        self.assertContains(response, "https://wa.me/56912345678?text=")
        self.assertContains(response, "data-order-tracking")

    def test_success_page_shows_delivery_fee_breakdown(self):
        order = self.make_order()
        response = self.client.get(reverse("order_success", kwargs={"token": order.token}))
        self.assertContains(response, "Delivery")
        self.assertContains(response, "$2.000")
        self.assertContains(response, "$7.990")

    def test_success_page_has_receipt_download_and_view_order_link(self):
        order = self.make_order()
        response = self.client.get(reverse("order_success", kwargs={"token": order.token}))
        self.assertContains(response, "Descargar comprobante (PDF)")
        self.assertContains(response, reverse("order_receipt", kwargs={"token": order.token}))
        self.assertContains(response, "Ver mi pedido")
        self.assertContains(response, "Acceso interno")
        self.assertContains(response, reverse("cocina_login"))

    def test_receipt_pdf_download(self):
        order = self.make_order()
        response = self.client.get(reverse("order_receipt", kwargs={"token": order.token}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn(".pdf", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-1.4"))
        self.assertIn(b"COMPROBANTE", response.content.upper())

    def test_receipt_unknown_token_returns_404(self):
        response = self.client.get(
            reverse("order_receipt", kwargs={"token": "00000000-0000-0000-0000-000000000000"})
        )
        self.assertEqual(response.status_code, 404)

    def test_unknown_token_returns_404(self):
        response = self.client.get(
            reverse("order_success", kwargs={"token": "00000000-0000-0000-0000-000000000000"})
        )
        self.assertEqual(response.status_code, 404)

    def test_status_endpoint(self):
        order = self.make_order()
        response = self.client.get(reverse("order_status", kwargs={"token": order.token}))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "pendiente")
        self.assertEqual(payload["progress_step"], 1)
        self.assertFalse(payload["is_final"])

        order.status = Order.Status.READY
        order.save(update_fields=["status", "updated_at"])
        payload = self.client.get(reverse("order_status", kwargs={"token": order.token})).json()
        self.assertEqual(payload["status"], "listo")
        self.assertEqual(payload["progress_step"], 3)

    def test_without_business_whatsapp_hides_button(self):
        order = self.make_order()
        with override_settings(BUSINESS_WHATSAPP=""):
            response = self.client.get(reverse("order_success", kwargs={"token": order.token}))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "https://wa.me/56912345678?text=")


class KitchenTests(MenuBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.staff = User.objects.create_user(
            username="chef", password="clave-segura", is_staff=True, first_name="Chef"
        )
        cls.normal = User.objects.create_user(username="cliente", password="clave-segura")

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("cocina_panel"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("cocina_login"), response["Location"])

    def test_non_staff_gets_403(self):
        self.client.force_login(self.normal)
        response = self.client.get(reverse("cocina_panel"))
        self.assertEqual(response.status_code, 403)

    def test_login_page_and_login_flow(self):
        response = self.client.get(reverse("cocina_login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ingresa al panel")

        response = self.client.post(
            reverse("cocina_login"),
            {"username": "chef", "password": "clave-segura"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pedidos de")

    def test_staff_can_view_panel_and_link(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("cocina_panel"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pedidos de")
        self.assertContains(response, "data-kitchen-root")

        response = self.client.get(reverse("cocina_link"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("menu"))

    @override_settings(PUBLIC_BASE_URL="https://monsterfood.cl")
    def test_share_link_uses_public_base_url(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("cocina_link"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://monsterfood.cl/")
        self.assertNotContains(response, "share-warning")

    def test_advance_and_cancel_order_actions(self):
        order = self.create_order_in_db()
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "advance", "volver": "activos"},
        )
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)

        response = self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "cancel", "volver": "activos"},
        )
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)

        # Un pedido entregado no se puede cancelar.
        order.status = Order.Status.DELIVERED
        order.save(update_fields=["status", "updated_at"])
        self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "cancel"},
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)

    @override_settings(
        WHATSAPP_CLOUD_TOKEN="token-de-prueba",
        WHATSAPP_PHONE_NUMBER_ID="123456789",
        BUSINESS_NAME="Monsterfood Chile",
    )
    @mock.patch("pedidos.notifications.urlopen")
    def test_ready_delivery_does_not_send_automatic_customer_whatsapp(self, urlopen_mock):
        order = self.create_order_in_db(status=Order.Status.PREPARING)
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "advance", "volver": "activos"},
        )
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        urlopen_mock.assert_not_called()

    def test_non_staff_cannot_execute_actions_or_fetch_updates(self):
        order = self.create_order_in_db()
        self.client.force_login(self.normal)
        response = self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "advance"},
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse("cocina_updates"))
        self.assertEqual(response.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_kitchen_updates_json(self):
        self.create_order_in_db()
        self.client.force_login(self.staff)
        response = self.client.get(reverse("cocina_updates"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["active_count"], 1)
        self.assertEqual(payload["pending_count"], 1)
        self.assertTrue(payload["latest"])

    def test_panel_filter(self):
        self.create_order_in_db(status=Order.Status.PENDING)
        self.create_order_in_db(status=Order.Status.READY)
        self.client.force_login(self.staff)
        response = self.client.get(reverse("cocina_panel") + "?estado=preparando")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["orders"]), [])

        response = self.client.get(reverse("cocina_panel") + "?estado=inventado")
        self.assertEqual(response.context["filter_key"], "activos")
        self.assertEqual(len(response.context["orders"]), 2)

    def test_logout_requires_post(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("cocina_logout")).status_code, 405)
        response = self.client.post(reverse("cocina_logout"))
        self.assertEqual(response.status_code, 302)


@override_settings(COURIER_WHATSAPP="56977778888")
class CourierTests(MenuBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.staff = User.objects.create_user(
            username="chef", password="clave-segura", is_staff=True, first_name="Chef"
        )
        cls.normal = User.objects.create_user(username="cliente", password="clave-segura")

    def test_courier_panel_requires_staff(self):
        response = self.client.get(reverse("reparto_panel"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("cocina_login"), response["Location"])

        self.client.force_login(self.normal)
        self.assertEqual(self.client.get(reverse("reparto_panel")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reparto_updates")).status_code, 403)

    def test_courier_panel_lists_delivery_with_ingredients_and_collect(self):
        order = self.create_order_in_db()
        order.status = Order.Status.READY
        order.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.staff)

        response = self.client.get(reverse("reparto_panel"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, order.display_code)
        self.assertContains(response, "Calle Falsa 456")
        self.assertContains(response, "Hamburguesa de prueba")
        self.assertContains(response, "$11.980")
        self.assertContains(response, "data-reparto-root")
        self.assertContains(response, "https://www.google.com/maps/search/")

    def test_courier_panel_excludes_pickup_orders(self):
        pickup = Order.objects.create(
            customer_name="Retiro",
            customer_phone="+56 9 1111 2222",
            delivery_method=Order.DeliveryMethod.PICKUP,
            payment_method=Order.PaymentMethod.ON_SITE,
            total=Decimal("5990"),
        )
        self.client.force_login(self.staff)
        response = self.client.get(reverse("reparto_panel"))
        self.assertNotContains(response, "Retiro")
        payload = self.client.get(reverse("reparto_updates")).json()
        self.assertEqual(payload["orders"], [])

    def test_courier_updates_payload(self):
        order = self.create_order_in_db()
        order.status = Order.Status.READY
        order.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.staff)

        payload = self.client.get(reverse("reparto_updates")).json()
        self.assertEqual(payload["ready_count"], 1)
        self.assertEqual(len(payload["orders"]), 1)
        item = payload["orders"][0]
        self.assertTrue(item["is_ready"])
        self.assertEqual(item["address"], "Calle Falsa 456")
        self.assertEqual(item["items"][0]["quantity"], 2)
        self.assertEqual(item["amount_to_collect_clp"], "$11.980")
        self.assertIn("wa.me/56977778888", item["courier_wa_url"])
        self.assertTrue(item["maps_url"].startswith("https://www.google.com/maps/search/"))

    def test_mark_delivered_from_courier_panel_redirects_back(self):
        order = self.create_order_in_db(status=Order.Status.READY)
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("cocina_order_action"),
            {"order_id": order.pk, "action": "advance", "origen": "reparto"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("reparto_panel"))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)
