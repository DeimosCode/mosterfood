from django.contrib import admin

from .models import Category, Order, OrderItem, Product

admin.site.site_header = "Monsterfood Chile · Administración"
admin.site.site_title = "Monsterfood"
admin.site.index_title = "Gestión de la tienda"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "icon", "order", "is_active")
    list_editable = ("order", "is_active")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "is_featured", "is_active", "order")
    list_editable = ("price", "is_featured", "is_active", "order")
    list_filter = ("category", "is_active", "is_featured")
    search_fields = ("name", "description")
    list_select_related = ("category",)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "product_name", "unit_price", "quantity", "notes")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "customer_name",
        "customer_phone",
        "delivery_method",
        "payment_method",
        "payment_status",
        "status",
        "delivery_fee",
        "total",
        "created_at",
    )
    list_filter = ("status", "delivery_method", "payment_method", "created_at")
    search_fields = ("customer_name", "customer_phone", "address", "id")
    list_select_related = False
    date_hierarchy = "created_at"
    inlines = [OrderItemInline]
    readonly_fields = (
        "token",
        "subtotal",
        "delivery_fee",
        "total",
        "payment_reference",
        "payment_preference_id",
        "payment_order_id",
        "webpay_token",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        ("Cliente", {"fields": ("customer_name", "customer_phone")}),
        (
            "Entrega y pago",
            {
                "fields": (
                    "delivery_method",
                    "address",
                    "payment_method",
                    "payment_status",
                    "payment_reference",
                    "payment_preference_id",
                    "payment_order_id",
                    "webpay_token",
                )
            },
        ),
        ("Pedido", {"fields": ("status", "subtotal", "delivery_fee", "total", "notes")}),
        ("Registro", {"fields": ("token", "created_at", "updated_at")}),
    )

    @admin.display(description="Pedido", ordering="-id")
    def code(self, obj):
        return obj.display_code


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product_name", "quantity", "unit_price")
    search_fields = ("product_name", "order__customer_name")
