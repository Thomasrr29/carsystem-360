"""Arranque: `python -m app`. Lee el puerto de PORT, como lo entrega Railway."""

import os

import uvicorn

from . import config


def main() -> None:
    puerto = int(os.environ.get("PORT", "8000"))
    # En la nube escucha en todas las interfaces; en el portátil, solo en la propia máquina.
    host = "0.0.0.0" if config.en_railway() or os.environ.get("PORT") else "127.0.0.1"
    uvicorn.run("app.main:app", host=host, port=puerto, workers=1, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
