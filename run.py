"""Start AMBER: python run.py  (then open http://localhost:8000)."""
import socket

import uvicorn

from amber.config import settings


def _lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packets are sent; picks the LAN interface
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    print(f"\n  AMBER – AI Procurement Assistant")
    print(f"  Laptop:  http://localhost:{settings.port}")
    if settings.host == "0.0.0.0":
        print(f"  Phone:   http://{_lan_ip()}:{settings.port}   (same Wi-Fi network)\n")
    uvicorn.run("amber.api.app:app", host=settings.host, port=settings.port, log_level="info")
