"""Comprobante PDF de un pedido, generado sin dependencias externas."""
from __future__ import annotations

from django.utils import timezone

from .utils import format_clp

PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89
MARGIN = 42.0
CONTENT_WIDTH = PAGE_WIDTH - (MARGIN * 2)
INK = (0.10, 0.08, 0.07)
MUTED = (0.38, 0.34, 0.31)
YELLOW = (0.92, 0.60, 0.16)
RED = (0.80, 0.16, 0.11)
LINE = (0.84, 0.80, 0.76)


def _escape_pdf_text(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def _latin(value: str) -> str:
    """Convierte a caracteres representables en WinAnsi/latin-1."""
    replacements = {
        "—": "-",
        "–": "-",
        "•": "-",
        "…": "...",
        "’": "'",
        "“": '"',
        "”": '"',
        "₫": "CLP",
    }
    text = str(value or "")
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _wrap(text: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in _latin(text).split():
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


class _PdfBuilder:
    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.commands: list[str] = []
        self.y = PAGE_HEIGHT - MARGIN
        self._new_page()

    def _new_page(self) -> None:
        self.commands = []
        self.pages.append(self.commands)
        self.y = PAGE_HEIGHT - MARGIN

    def ensure_space(self, height: float) -> None:
        if self.y - height < MARGIN + 38:
            self._new_page()

    def text(
        self,
        x: float,
        y: float,
        value: str,
        *,
        font: str = "F1",
        size: float = 10,
        color: tuple[float, float, float] = INK,
    ) -> None:
        safe = _escape_pdf_text(_latin(value))
        self.commands.append(
            f"BT /{font} {size:.2f} Tf {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"{x:.2f} {y:.2f} Td ({safe}) Tj ET"
        )

    def text_right(
        self,
        x_right: float,
        y: float,
        value: str,
        *,
        font: str = "F1",
        size: float = 10,
        color: tuple[float, float, float] = INK,
    ) -> None:
        approx_width = len(_latin(value)) * size * 0.52
        self.text(x_right - approx_width, y, value, font=font, size=size, color=color)

    def line(self, x1: float, y1: float, x2: float, y2: float, color=LINE, width: float = 0.8) -> None:
        self.commands.append(
            f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width:.2f} w "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S"
        )

    def rect(self, x: float, y: float, w: float, h: float, color) -> None:
        self.commands.append(
            f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re f"
        )

    def build(self) -> bytes:
        page_objects: list[bytes] = []
        page_ids: list[int] = []
        object_count = 4 + (len(self.pages) * 2)
        for index, commands in enumerate(self.pages):
            page_id = 5 + (index * 2)
            content_id = page_id + 1
            page_ids.append(page_id)
            stream = "\n".join(commands).encode("latin-1", errors="replace")
            page_obj = (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "
                f"{PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("latin-1")
            content_obj = (
                f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
                + stream
                + b"\nendstream"
            )
            page_objects.append(page_obj)
            page_objects.append(content_obj)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects: list[bytes] = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1"),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            *page_objects,
        ]
        assert len(objects) == object_count

        buffer = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = []
        for number, obj in enumerate(objects, start=1):
            offsets.append(len(buffer))
            buffer.extend(f"{number} 0 obj\n".encode("latin-1"))
            buffer.extend(obj)
            buffer.extend(b"\nendobj\n")
        xref_offset = len(buffer)
        buffer.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
        buffer.extend(b"0000000000 65535 f \n")
        for offset in offsets:
            buffer.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
        buffer.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref_offset}\n%%EOF\n"
            ).encode("latin-1")
        )
        return bytes(buffer)


def build_order_receipt_pdf(order, business_name: str) -> bytes:
    pdf = _PdfBuilder()
    left = MARGIN
    right = PAGE_WIDTH - MARGIN

    # Encabezado
    pdf.rect(MARGIN, PAGE_HEIGHT - MARGIN - 4, CONTENT_WIDTH, 4, YELLOW)
    y = PAGE_HEIGHT - MARGIN - 34
    pdf.text(left, y, business_name.upper(), font="F2", size=22, color=INK)
    pdf.text(left, y - 16, "Comprobante de pedido", font="F2", size=11, color=RED)
    pdf.text_right(right, y, f"Pedido {order.display_code}", font="F2", size=16, color=INK)
    pdf.text_right(
        right,
        y - 16,
        timezone.localtime(order.created_at).strftime("%d/%m/%Y %H:%M"),
        size=9,
        color=MUTED,
    )
    y -= 38
    pdf.line(left, y, right, y, color=LINE, width=1)
    y -= 22

    # Datos del cliente y entrega
    rows = [
        ("Cliente", order.customer_name),
        ("Teléfono", order.customer_phone),
        ("Entrega", order.get_delivery_method_display()),
    ]
    if order.delivery_method == order.DeliveryMethod.DELIVERY:
        rows.append(("Dirección", order.address or "Sin dirección"))
        if order.map_url:
            rows.append(("Mapa", order.map_url))
    rows.append(("Pago", order.get_payment_method_display()))
    if order.is_mercado_pago or order.is_webpay:
        rows.append(("Estado del pago", order.get_payment_status_display()))
    elif order.delivery_method == order.DeliveryMethod.DELIVERY:
        rows.append(("Monto a pagar al recibir", format_clp(order.amount_to_collect)))
    else:
        rows.append(("Monto a pagar al retirar", format_clp(order.amount_to_collect)))

    for label, value in rows:
        wrapped = _wrap(value, 72)
        pdf.ensure_space(16 + (len(wrapped) - 1) * 12)
        pdf.text(left, pdf.y, f"{label}:", font="F2", size=9.5, color=MUTED)
        pdf.text(left + 112, pdf.y, wrapped[0], size=9.5, color=INK)
        pdf.y -= 14
        for extra in wrapped[1:]:
            pdf.text(left + 112, pdf.y, extra, size=9.5, color=INK)
            pdf.y -= 12
    pdf.y -= 6

    # Tabla de productos
    pdf.ensure_space(56)
    pdf.line(left, pdf.y + 5, right, pdf.y + 5, color=INK, width=0.8)
    pdf.text(left, pdf.y - 9, "CANT.", font="F2", size=8.5, color=MUTED)
    pdf.text(left + 46, pdf.y - 9, "PRODUCTO", font="F2", size=8.5, color=MUTED)
    pdf.text_right(left + 422, pdf.y - 9, "UNITARIO", font="F2", size=8.5, color=MUTED)
    pdf.text_right(right, pdf.y - 9, "TOTAL", font="F2", size=8.5, color=MUTED)
    pdf.y -= 22

    for item in order.items.all():
        product_name = item.product_name
        name_lines = _wrap(product_name, 42)
        pdf.ensure_space(18 + len(name_lines) * 11)
        pdf.text(left, pdf.y, str(item.quantity), font="F2", size=10, color=INK)
        pdf.text(left + 46, pdf.y, name_lines[0], size=10, color=INK)
        pdf.text_right(left + 422, pdf.y, format_clp(item.unit_price), size=9.5, color=INK)
        pdf.text_right(right, pdf.y, format_clp(item.line_total), font="F2", size=10, color=INK)
        pdf.y -= 14
        for extra in name_lines[1:]:
            pdf.text(left + 46, pdf.y, extra, size=10, color=INK)
            pdf.y -= 12
        description = getattr(item.product, "description", "") if item.product else ""
        if description:
            for line in _wrap(f"Ingredientes: {description}", 74):
                pdf.ensure_space(12)
                pdf.text(left + 46, pdf.y, line, size=8.5, color=MUTED)
                pdf.y -= 11
        if item.notes:
            for line in _wrap(f"Nota: {item.notes}", 74):
                pdf.ensure_space(12)
                pdf.text(left + 46, pdf.y, line, size=8.5, color=MUTED)
                pdf.y -= 11
        pdf.y -= 4
        pdf.line(left, pdf.y + 3, right, pdf.y + 3, color=LINE, width=0.5)

    # Totales
    pdf.ensure_space(92)
    totals_x = left + 335
    pdf.y -= 8
    pdf.text(totals_x, pdf.y, "Subtotal", size=9.5, color=MUTED)
    pdf.text_right(right, pdf.y, format_clp(order.subtotal), size=9.5, color=INK)
    pdf.y -= 16
    pdf.text(totals_x, pdf.y, "Delivery", size=9.5, color=MUTED)
    pdf.text_right(right, pdf.y, format_clp(order.delivery_fee), size=9.5, color=INK)
    pdf.y -= 8
    pdf.line(totals_x, pdf.y, right, pdf.y, color=INK, width=0.8)
    pdf.y -= 20
    pdf.text(totals_x, pdf.y, "TOTAL", font="F2", size=12, color=INK)
    pdf.text_right(right, pdf.y, format_clp(order.total), font="F2", size=16, color=RED)
    pdf.y -= 26

    if order.notes:
        pdf.ensure_space(44)
        pdf.text(left, pdf.y, "Comentarios del pedido", font="F2", size=9.5, color=MUTED)
        pdf.y -= 14
        for line in _wrap(order.notes, 86):
            pdf.ensure_space(12)
            pdf.text(left, pdf.y, line, size=9.5, color=INK)
            pdf.y -= 12
        pdf.y -= 6

    # Pie
    pdf.line(left, MARGIN + 24, right, MARGIN + 24, color=LINE, width=0.6)
    pdf.text(
        left,
        MARGIN + 10,
        f"Gracias por tu pedido en {business_name}. Conserva este comprobante.",
        size=8.5,
        color=MUTED,
    )
    pdf.text_right(
        right,
        MARGIN + 10,
        f"Emitido {timezone.localtime().strftime('%d/%m/%Y %H:%M')}",
        size=8,
        color=MUTED,
    )
    return pdf.build()
