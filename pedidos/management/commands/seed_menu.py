"""Carga o actualiza la carta inicial: `python manage.py seed_menu`."""
from django.core.management.base import BaseCommand
from django.db import transaction

from pedidos.menu_data import MENU_INICIAL
from pedidos.models import Category, Product


class Command(BaseCommand):
    help = "Crea o actualiza las categorías y productos de la carta inicial."

    @transaction.atomic
    def handle(self, *args, **options):
        categories_created = products_created = products_updated = 0
        valid_category_ids = []

        for category_order, category_data in enumerate(MENU_INICIAL, start=1):
            category, created = Category.objects.update_or_create(
                slug=category_data["slug"],
                defaults={
                    "name": category_data["name"],
                    "icon": category_data["icon"],
                    "tagline": category_data.get("tagline", ""),
                    "order": category_order,
                    "is_active": True,
                },
            )
            valid_category_ids.append(category.pk)
            categories_created += int(created)

            valid_ids = []
            for product_order, product_data in enumerate(category_data["products"], start=1):
                product, created = Product.objects.update_or_create(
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
                valid_ids.append(product.pk)
                if created:
                    products_created += 1
                else:
                    products_updated += 1

            # Si un producto de la carta ya no existe en los datos, se desactiva
            # (no se borra para no romper pedidos históricos).
            category.products.exclude(pk__in=valid_ids).update(is_active=False)

        # Las categorías que ya no forman parte de la carta se ocultan.
        Category.objects.exclude(pk__in=valid_category_ids).update(is_active=False)

        self.stdout.write(
            self.style.SUCCESS(
                f"Carta lista: {categories_created} categorías nuevas, "
                f"{products_created} productos creados y {products_updated} actualizados."
            )
        )
