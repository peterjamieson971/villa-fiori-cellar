"""Run the Cellar on two ports from one process, so both share the same live updates:

- 8099: the full app (Home Assistant ingress, tablets, the bar handheld) — home network only.
- 8766: the guest door for phones on the Stagger Inn Wi-Fi — the menu and ordering, nothing else.
  The UniFi firewall lets Stagger Inn reach this port and no other.
"""
import asyncio

import uvicorn

from .main import app

GUEST_PORT = 8766


async def main() -> None:
    common = dict(app=app, host="0.0.0.0", proxy_headers=True, forwarded_allow_ips="*", log_level="info")
    full = uvicorn.Server(uvicorn.Config(port=8099, **common))
    guest = uvicorn.Server(uvicorn.Config(port=GUEST_PORT, lifespan="off", **common))
    await asyncio.gather(full.serve(), guest.serve())


if __name__ == "__main__":
    asyncio.run(main())
