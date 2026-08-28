import io
import os
import re
from datetime import datetime
from xml.sax.saxutils import escape as _xml_escape

import requests

from server import utils

# Volumen por defecto configurable mediante variable de entorno o parámetro del MCP
DEFAULT_TARGET_VOLUME = os.environ.get(
    "PDF_TARGET_VOLUME",
    "/Volumes/sbx_migration_development/default/test_target_pdf_mcp",
)


def _upload_pdf_to_volume(w, target_path: str, pdf_bytes: bytes, overwrite: bool) -> None:
    """Sube el PDF llamando directamente a la API REST de Files (PUT).

    w.files.upload() usa detección interna de stream (seekable/len) cuyo
    comportamiento cambia según el entorno de ejecución -- probado: tipos de
    'contents' (bytes, BytesIO) que funcionan en local fallan dentro de la
    Databricks App desplegada. El PUT directo evita esa ambigüedad.
    """
    headers = w.config.authenticate()
    headers["Content-Type"] = "application/octet-stream"
    url = f"{w.config.host.rstrip('/')}/api/2.0/fs/files{target_path}"
    response = requests.put(
        url, params={"overwrite": str(overwrite).lower()}, data=pdf_bytes, headers=headers
    )
    response.raise_for_status()


def _slugify(text: str) -> str:
    """Genera un nombre de archivo seguro a partir del título."""
    cleaned = re.sub(r"[^\w\s-]", "", text.strip().lower())
    cleaned = re.sub(r"[-\s]+", "_", cleaned)
    return cleaned[:50] if cleaned else "documento"


def _normalize_volume_path(
    volume_path: str = "",
    target_volume: str = "",
    catalog: str = "",
    schema: str = "",
    volume: str = "",
    filename: str = "",
    title: str = "",
) -> str:
    """Normaliza y valida la ruta de destino dentro de Unity Catalog Volumes."""
    # 1. Si se especifica una ruta completa explícita en volume_path
    if volume_path and volume_path.strip():
        path = volume_path.strip().replace("\\", "/")
        if path.startswith("dbfs:"):
            path = path[5:]
        if not path.startswith("/"):
            path = "/" + path
        if not path.startswith("/Volumes/"):
            if path.startswith("/Volumes"):
                pass
            else:
                path = "/Volumes" + path
        return path

    # 2. Si se especifican catálogo, esquema y volumen por separado
    provided = [bool(catalog and catalog.strip()), bool(schema and schema.strip()), bool(volume and volume.strip())]
    if any(provided) and not all(provided):
        raise ValueError(
            "Debes especificar 'catalog', 'schema' y 'volume' juntos, o usar "
            "'target_volume'/'volume_path' en su lugar."
        )
    if catalog and schema and volume:
        clean_filename = filename.strip() if filename else f"{_slugify(title)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        if not clean_filename.lower().endswith(".pdf"):
            clean_filename += ".pdf"
        return f"/Volumes/{catalog.strip()}/{schema.strip()}/{volume.strip()}/{clean_filename}"

    # 3. Usar target_volume (o por defecto DEFAULT_TARGET_VOLUME)
    base_volume = (target_volume.strip() if target_volume else DEFAULT_TARGET_VOLUME).replace("\\", "/")
    if base_volume.startswith("dbfs:"):
        base_volume = base_volume[5:]
    if not base_volume.startswith("/"):
        base_volume = "/" + base_volume
    if not base_volume.startswith("/Volumes/"):
        if base_volume.startswith("/Volumes"):
            pass
        else:
            base_volume = "/Volumes" + base_volume

    clean_filename = filename.strip() if filename else f"{_slugify(title)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    if not clean_filename.lower().endswith(".pdf"):
        clean_filename += ".pdf"

    return f"{base_volume.rstrip('/')}/{clean_filename}"



def _build_fallback_pdf(title: str, content: str, author: str = "") -> bytes:
    """Generador PDF 1.4 básico como fallback sin dependencias externas."""
    lines = [f"{title.upper()}", f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"]
    if author:
        lines.insert(1, f"Autor: {author}")
    lines.append("")
    lines.extend(content.splitlines())

    text_stream = "BT /F1 12 Tf 50 750 Td 14 TL\n"
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_stream += f"({escaped}) '\n"
    text_stream += "ET\n"

    encoded_text_stream = text_stream.encode("latin-1", errors="replace")
    stream_len = len(encoded_text_stream)

    stream_obj = f"4 0 obj\n<</Length {stream_len}>>\nstream\n".encode("latin-1") + encoded_text_stream + b"endstream\nendobj\n"

    pdf_parts = [
        b"%PDF-1.4\n",
        b"1 0 obj <</Type /Catalog /Pages 2 0 R>> endobj\n",
        b"2 0 obj <</Type /Pages /Kids [3 0 R] /Count 1>> endobj\n",
        b"3 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources <</Font <</F1 5 0 R>>>>>> endobj\n",
        stream_obj,
        b"5 0 obj <</Type /Font /Subtype /Type1 /BaseFont /Helvetica>> endobj\n",
        b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000224 00000 n \n0000000350 00000 n \n",
        b"trailer <</Size 6 /Root 1 0 R>>\nstartxref\n430\n%%EOF\n",
    ]
    return b"".join(pdf_parts)


def _build_pdf_bytes(title: str, content: str, author: str = "") -> bytes:
    """Genera los bytes de un documento PDF formateado."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=54,
            leftMargin=54,
            topMargin=54,
            bottomMargin=54,
        )

        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "DocTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=colors.HexColor("#1B365D"),
            spaceAfter=6,
        )

        subtitle_style = ParagraphStyle(
            "DocSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#666666"),
            spaceAfter=10,
        )

        heading2_style = ParagraphStyle(
            "DocHeading2",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=colors.HexColor("#2E5B88"),
            spaceBefore=12,
            spaceAfter=6,
        )

        body_style = ParagraphStyle(
            "DocBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#222222"),
            spaceAfter=8,
        )

        story = []

        # Título
        story.append(Paragraph(_xml_escape(title), title_style))

        # Metadatos / Subtítulo
        meta_items = []
        if author:
            meta_items.append(f"Autor: {_xml_escape(author)}")
        meta_items.append(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        story.append(Paragraph(" | ".join(meta_items), subtitle_style))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#DDDDDD"), spaceAfter=14))

        # Párrafos y secciones de contenido
        # El contenido se escapa (& < >) antes de pasarlo a Paragraph: ReportLab
        # interpreta el texto como un mini-XML, y sin escapar cualquier '<...>'
        # que "parezca" una etiqueta (ej. un email) se elimina en silencio.
        for block in content.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            if block.startswith("## "):
                story.append(Paragraph(_xml_escape(block[3:].strip()), heading2_style))
            elif block.startswith("# "):
                story.append(Paragraph(_xml_escape(block[2:].strip()), title_style))
            else:
                formatted = _xml_escape(block).replace("\n", "<br/>")
                story.append(Paragraph(formatted, body_style))

        doc.build(story)
        return buffer.getvalue()

    except ImportError:
        return _build_fallback_pdf(title, content, author)


def load_tools(mcp_server):
    """Registra las tools MCP del servidor. Agrega nuevas tools aquí."""

    @mcp_server.tool(name="pdf_generator_health")
    def health() -> dict:
        """Verifica que el servidor MCP está activo."""
        return {"status": "healthy", "message": "pdf-generator-mcp is healthy."}

    @mcp_server.tool(name="pdf_generator_get_current_user")
    def get_current_user() -> dict:
        """Devuelve el usuario autenticado que está llamando al servidor MCP."""
        try:
            w = utils.get_user_authenticated_workspace_client()
            user = w.current_user.me()
            return {
                "display_name": user.display_name,
                "user_name": user.user_name,
                "active": user.active,
            }
        except Exception as e:
            return {"error": str(e), "message": "Failed to retrieve user information"}

    @mcp_server.tool(name="pdf_generator_generate_pdf_to_volume")
    def generate_pdf_to_volume(
        title: str = "",
        content: str = "",
        target_volume: str = DEFAULT_TARGET_VOLUME,
        filename: str = "",
        volume_path: str = "",
        catalog: str = "",
        schema: str = "",
        volume: str = "",
        author: str = "",
        overwrite: bool = True,
    ) -> dict:
        """Genera un archivo PDF a partir del título y contenido y lo guarda directamente en un volumen de Unity Catalog.

        Args:
            title: Título principal del documento PDF.
            content: Contenido textual del PDF (admite saltos de línea y secciones con '# ' o '## ').
            target_volume: Volumen de destino en Unity Catalog (por defecto: '/Volumes/sbx_migration_development/default/test_target_pdf_mcp').
            filename: Nombre del archivo PDF (ej. 'informe.pdf'). Si se omite, se genera automáticamente con el título y timestamp.
            volume_path: Ruta completa del archivo en el volumen (ej. '/Volumes/cat/sch/vol/archivo.pdf'). Si se indica, anula target_volume y filename.
            catalog: Nombre del catálogo de Unity Catalog (opcional si se usa target_volume o volume_path).
            schema: Nombre del esquema en Unity Catalog (opcional si se usa target_volume o volume_path).
            volume: Nombre del volumen en Unity Catalog (opcional si se usa target_volume o volume_path).
            author: Autor o entidad emisora del reporte (opcional).
            overwrite: Si es True (por defecto), sobreescribe el archivo si ya existe en el volumen.

        Returns:
            dict con status, volume_path, size_bytes y message.
        """
        if not title.strip() or not content.strip():
            return {
                "status": "error",
                "error": "Missing parameters",
                "message": "Debes proporcionar al menos 'title' y 'content' para generar el documento PDF.",
            }

        try:
            target_path = _normalize_volume_path(
                volume_path=volume_path,
                target_volume=target_volume,
                catalog=catalog,
                schema=schema,
                volume=volume,
                filename=filename,
                title=title,
            )

            # Generar el archivo PDF en memoria
            pdf_bytes = _build_pdf_bytes(title=title, content=content, author=author)

            # Se sube con la identidad de la app (service principal), no con la del
            # usuario que llama: escribir en el volumen es una operación de sistema y
            # el token de usuario reenviado solo tiene el scope que la app declara en
            # user_api_scopes (requiere aprobación de un admin de cuenta para ampliarlo).
            w = utils.get_workspace_client()

            _upload_pdf_to_volume(w, target_path, pdf_bytes, overwrite)

            return {
                "status": "success",
                "message": f"PDF generado y guardado exitosamente en el volumen '{target_path}'.",
                "volume_path": target_path,
                "size_bytes": len(pdf_bytes),
                "title": title,
                "author": author if author else None,
            }
        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "message": f"Error al generar o guardar el PDF en el volumen: {str(e)}",
            }

