from django.db import migrations

from pedidos.menu_data import MENU_INICIAL


def cargar_menu_inicial(apps, schema_editor):
    Category = apps.get_model("pedidos", "Category")
    Product = apps.get_model("pedidos", "Product")

    for category_order, category_data in enumerate(MENU_INICIAL, start=1):
        category, _ = Category.objects.update_or_create(
            slug=category_data["slug"],
            defaults={
                "name": category_data["name"],
                "icon": category_data["icon"],
                "tagline": category_data.get("tagline", ""),
                "order": category_order,
                "is_active": True,
            },
        )
        for product_order, product_data in enumerate(category_data["products"], start=1):
            Product.objects.update_or_create(
                category=category,
                name=product_data["name"],
                defaults={
                    "description": product_data.get("description", ""),
                    "price": product_data["price"],
                    "emoji": product_data.get("emoji", ""),
                    "is_featured": product_data.get("is_featured", False),
                    "is_active": True,
                    "order": product_order,
                },
            )


class Migration(migrations.Migration):

    dependencies = [
        ("pedidos", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(cargar_menu_inicial, migrations.RunPython.noop),
    ]
