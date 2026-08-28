#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

cd "$PROJECT_ROOT"
echo "Sincronizando dependencias..."
uv sync

echo "Iniciando MCP server en http://localhost:8000 (Ctrl+C para detener)"
uv run pdf-generator-mcp
