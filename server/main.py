import argparse
import os

import uvicorn


def main():
    # Databricks Apps inyecta el puerto asignado en DATABRICKS_APP_PORT; la app
    # debe escuchar ahí para que el proxy/health-check la encuentre, si no la
    # App queda como "Unavailable".
    default_port = int(os.environ.get("DATABRICKS_APP_PORT", 8000))

    parser = argparse.ArgumentParser(description="Start the MCP server")
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help="Puerto del servidor (default: DATABRICKS_APP_PORT o 8000)",
    )
    args = parser.parse_args()

    uvicorn.run(
        "server.app:combined_app",
        host="0.0.0.0",
        port=args.port,
    )
