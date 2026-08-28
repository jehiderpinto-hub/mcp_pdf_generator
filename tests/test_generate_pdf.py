import io
from unittest.mock import MagicMock

import pytest
from pypdf import PdfReader

from server.tools import load_tools


class _FakeMCP:
    """Captura las tools registradas via @mcp_server.tool sin depender de fastmcp/HTTP."""

    def __init__(self):
        self.tools = {}

    def tool(self, fn=None, *, name=None, **_kwargs):
        def register(target):
            self.tools[name or target.__name__] = target
            return target

        if fn is not None:
            return register(fn)
        return register


@pytest.fixture
def tools():
    mcp = _FakeMCP()
    load_tools(mcp)
    return mcp.tools


def _fake_workspace_client():
    client = MagicMock()
    client.config.authenticate.return_value = {"Authorization": "Bearer fake-token"}
    client.config.host = "https://example.cloud.databricks.com"
    return client


def test_generate_pdf_uploads_to_expected_path(tools, monkeypatch):
    fake_response = MagicMock(status_code=204)
    fake_put = MagicMock(return_value=fake_response)
    monkeypatch.setattr("server.tools.requests.put", fake_put)
    monkeypatch.setattr(
        "server.tools.utils.get_workspace_client", _fake_workspace_client
    )

    result = tools["pdf_generator_generate_pdf_to_volume"](
        title="Reporte",
        content="Contenido del reporte.",
        catalog="main",
        schema="default",
        volume="reportes",
        filename="informe.pdf",
    )

    assert result["status"] == "success"
    assert result["volume_path"] == "/Volumes/main/default/reportes/informe.pdf"
    fake_put.assert_called_once()
    _, kwargs = fake_put.call_args
    assert kwargs["params"] == {"overwrite": "true"}
    assert isinstance(kwargs["data"], bytes)
    assert kwargs["headers"]["Authorization"] == "Bearer fake-token"
    assert kwargs["headers"]["Content-Type"] == "application/octet-stream"
    fake_response.raise_for_status.assert_called_once()


def test_generate_pdf_requires_title_and_content(tools):
    result = tools["pdf_generator_generate_pdf_to_volume"](title="", content="")
    assert result["status"] == "error"


def test_generate_pdf_rejects_partial_catalog_schema_volume(tools, monkeypatch):
    fake_put = MagicMock()
    monkeypatch.setattr("server.tools.requests.put", fake_put)
    monkeypatch.setattr(
        "server.tools.utils.get_workspace_client", _fake_workspace_client
    )

    result = tools["pdf_generator_generate_pdf_to_volume"](
        title="Reporte", content="Contenido", catalog="main", schema="default", volume=""
    )

    assert result["status"] == "error"
    fake_put.assert_not_called()


def test_generate_pdf_preserves_special_characters(tools, monkeypatch):
    fake_response = MagicMock(status_code=204)
    fake_put = MagicMock(return_value=fake_response)
    monkeypatch.setattr("server.tools.requests.put", fake_put)
    monkeypatch.setattr(
        "server.tools.utils.get_workspace_client", _fake_workspace_client
    )

    content = "Nombre & Cia S.A. <info@empresa.com>"
    result = tools["pdf_generator_generate_pdf_to_volume"](
        title="Reporte", content=content, catalog="main", schema="default", volume="reportes"
    )

    assert result["status"] == "success"
    _, kwargs = fake_put.call_args
    text = PdfReader(io.BytesIO(kwargs["data"])).pages[0].extract_text()
    assert content in text
