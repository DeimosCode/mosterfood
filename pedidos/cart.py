"""Carrito de compras basado en la sesión del usuario."""
from decimal import Decimal

from django.conf import settings

from .models import Product
from .utils import format_clp

CART_SESSION_KEY = "pedidos_cart"
MAX_QUANTITY = 20
MAX_NOTE_LENGTH = 200
MAX_LINES = 40


def clean_note(text) -> str:
    return " ".join(str(text or "").split())[:MAX_NOTE_LENGTH]


class Cart:
    """Carrito guardado en `request.session` como {product_id: {qty, notes}}."""

    def __init__(self, request):
        self.session = request.session
        raw = self.session.get(CART_SESSION_KEY, {})
        self._items: dict[str, dict] = {}
        if isinstance(raw, dict):
            for key, value in raw.items():
                try:
                    product_id = str(int(key))
                    qty = int(value.get("qty", 0))
                except (TypeError, ValueError, AttributeError):
                    continue
                if qty > 0:
                    self._items[product_id] = {
                        "qty": min(qty, MAX_QUANTITY),
                        "notes": clean_note(value.get("notes", "")) if isinstance(value, dict) else "",
                    }

    # -- Persistencia ---------------------------------------------------------
    def _save(self) -> None:
        if self._items:
            self.session[CART_SESSION_KEY] = self._items
        else:
            self.session.pop(CART_SESSION_KEY, None)
        self.session.modified = True

    # -- Operaciones ----------------------------------------------------------
    def add(self, product: Product, quantity: int = 1, notes: str | None = None) -> bool:
        """Agrega unidades de un producto. Devuelve False si el carrito está lleno."""
        key = str(product.pk)
        if key not in self._items and len(self._items) >= MAX_LINES:
            return False
        entry = self._items.get(key, {"qty": 0, "notes": ""})
        entry["qty"] = min(entry["qty"] + max(1, int(quantity)), MAX_QUANTITY)
        if notes is not None:
            cleaned = clean_note(notes)
            if cleaned:
                entry["notes"] = cleaned
        self._items[key] = entry
        self._save()
        return True

    def update(self, product_id: int | str, quantity: int, notes: str | None = None) -> bool:
        key = str(product_id)
        if key not in self._items:
            return False
        if quantity <= 0:
            del self._items[key]
        else:
            entry = self._items[key]
            entry["qty"] = min(int(quantity), MAX_QUANTITY)
            if notes is not None:
                entry["notes"] = clean_note(notes)
        self._save()
        return True

    def remove(self, product_id: int | str) -> bool:
        key = str(product_id)
        if key in self._items:
            del self._items[key]
            self._save()
            return True
        return False

    def clear(self) -> None:
        self._items = {}
        self._save()

    def __len__(self) -> int:
        return len(self._items)

    # -- Lectura --------------------------------------------------------------
    def detailed_items(self):
        """Devuelve (líneas con datos de producto, subtotal). Limpia ítems inválidos."""
        if not self._items:
            return [], Decimal("0")

        products = {
            str(product.pk): product
            for product in Product.objects.filter(
                pk__in=self._items.keys(),
                is_active=True,
                category__is_active=True,
            ).select_related("category")
        }

        missing = [key for key in self._items if key not in products]
        if missing:
            for key in missing:
                self._items.pop(key, None)
            self._save()

        items = []
        subtotal = Decimal("0")
        for key, entry in self._items.items():
            product = products[key]
            qty = entry["qty"]
            line_total = product.price * qty
            subtotal += line_total
            items.append(
                {
                    "product_id": product.pk,
                    "name": product.name,
                    "emoji": product.display_emoji,
                    "category": product.category.name,
                    "price": int(product.price),
                    "price_display": format_clp(product.price),
                    "qty": qty,
                    "notes": entry["notes"],
                    "line_total": int(line_total),
                    "line_total_display": format_clp(line_total),
                }
            )
        return items, subtotal

    def to_json(self) -> dict:
        items, subtotal = self.detailed_items()
        return {
            "items": items,
            "count": sum(item["qty"] for item in items),
            "subtotal": int(subtotal),
            "subtotal_display": format_clp(subtotal),
            "delivery_fee": settings.DELIVERY_FEE,
            "delivery_fee_display": format_clp(settings.DELIVERY_FEE),
        }
