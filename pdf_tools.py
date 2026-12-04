from io import BytesIO
from typing import TypedDict

from langchain_core.tools import tool
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError


class PDFInfo(TypedDict):
    pages: int
    page_sizes: list[tuple[float, float]]
    fields: dict[str, str]
    has_signature: bool


def reader(data: bytes):
    return PdfReader(BytesIO(data), strict=True)


@tool
def pdf_lesen(data: bytes) -> PDFInfo:
    """Liest Seitenzahl, Textfeldbezeichnungen und technische Signaturfelder lokal."""
    try:
        pdf = reader(data)
        fields = pdf.get_fields() or {}
        return {
            "pages": len(pdf.pages),
            "page_sizes": [(float(page.mediabox.width), float(page.mediabox.height)) for page in pdf.pages],
            "fields": {str(name): str(field.get("/TU") or name) for name, field in fields.items()
                       if field.get("/FT") == "/Tx" and "unterschrift" not in name.lower()
                       and not field.get("/Ff", 0) & 1},
            "has_signature": any(field.get("/FT") == "/Sig" and bool(field.get("/V"))
                                 for field in fields.values()),
        }
    except PyPdfError as exc:
        raise ValueError("PDF konnte lokal nicht gelesen werden.") from exc


@tool
def pdf_ausfuellen(data: bytes, werte: dict[str, str]) -> bytes:
    """Trägt bestätigte Textwerte lokal in eine Kopie des interaktiven PDFs ein."""
    try:
        writer = PdfWriter(clone_from=reader(data))
        writer.update_page_form_field_values(None, werte, auto_regenerate=False)
        stream = BytesIO()
        writer.write(stream)
        result = stream.getvalue()
        fields = reader(result).get_fields() or {}
        if any(fields.get(name, {}).get("/V") != value for name, value in werte.items()):
            raise ValueError("Nicht alle Textwerte wurden gespeichert. Arbeitskopie bleibt unverändert.")
        return result
    except PyPdfError as exc:
        raise ValueError("Textfelder konnten nicht sicher ausgefüllt werden.") from exc
