from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import views
from .forms import KitchenAuthenticationForm

urlpatterns = [
    # Tienda pública
    path("", views.menu, name="menu"),
    path("carrito/agregar/", views.cart_add, name="cart_add"),
    path("carrito/actualizar/", views.cart_update, name="cart_update"),
    path("carrito/eliminar/", views.cart_remove, name="cart_remove"),
    path("carrito/vaciar/", views.cart_clear, name="cart_clear"),
    path("pedidos/crear/", views.create_order, name="create_order"),
    path("pedido/<uuid:token>/", views.order_success, name="order_success"),
    path("pedido/<uuid:token>/comprobante.pdf", views.order_receipt, name="order_receipt"),
    path("pedido/<uuid:token>/estado/", views.order_status, name="order_status"),
    # Pago Mercado Pago (Checkout Pro), webhook y simulador local
    path(
        "pago/mercadopago/<uuid:token>/",
        views.mercado_pago_start,
        name="mercado_pago_start",
    ),
    path(
        "pago/mercadopago/<uuid:token>/retorno/",
        views.mercado_pago_return,
        name="mercado_pago_return",
    ),
    path("pago/mercadopago/webhook/", views.mercado_pago_webhook, name="mercado_pago_webhook"),
    path(
        "pago/mercadopago/<uuid:token>/simulador/",
        views.mercado_pago_demo,
        name="mercado_pago_demo",
    ),
    path(
        "pago/mercadopago/<uuid:token>/simulador/confirmar/",
        views.mercado_pago_demo_confirm,
        name="mercado_pago_demo_confirm",
    ),
    # Panel de cocina
    path(
        "cocina/login/",
        LoginView.as_view(
            template_name="pedidos/kitchen_login.html",
            authentication_form=KitchenAuthenticationForm,
            redirect_authenticated_user=True,
        ),
        name="cocina_login",
    ),
    path("cocina/logout/", LogoutView.as_view(), name="cocina_logout"),
    path("cocina/", views.kitchen_panel, name="cocina_panel"),
    path("cocina/pedido/accion/", views.kitchen_order_action, name="cocina_order_action"),
    path("cocina/api/actualizaciones/", views.kitchen_updates, name="cocina_updates"),
    path("cocina/enlace/", views.kitchen_link, name="cocina_link"),
    # Panel del repartidor
    path("reparto/", views.courier_panel, name="reparto_panel"),
    path("reparto/api/pedidos/", views.courier_updates, name="reparto_updates"),
]
