"""Entrypoint to launch Emu5G Collector and Web Dashboard together."""

import argparse
import os
import time

from emu5g.collector.collector import CollectorServer
from emu5g.common.simclock import LocalClock
from emu5g.web.app import EmuWebApp


def main() -> None:
    parser = argparse.ArgumentParser(description="Emu5G Web Dashboard & Collector")
    parser.add_argument("--host", default=os.environ.get("EMU5G_WEB_HOST", "127.0.0.100"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", os.environ.get("EMU5G_WEB_PORT", "8080"))))
    parser.add_argument("--collector-port", type=int, default=int(os.environ.get("EMU5G_COLLECTOR_PORT", "9999")))
    parser.add_argument("--air-host", default=os.environ.get("EMU5G_AIR_HOST", "127.0.0.1"))
    parser.add_argument("--air-port", type=int, default=int(os.environ.get("EMU5G_AIR_PORT", "38400")))
    parser.add_argument("--amf-ip", default=os.environ.get("EMU5G_AMF_IP", "127.0.0.5"))
    parser.add_argument("--amf-port", type=int, default=int(os.environ.get("EMU5G_AMF_PORT", "38412")))
    parser.add_argument("--no-live-nodes", action="store_true", help="Disable automatic live gNB/UE node lifecycle management")
    parser.add_argument(
        "--allow-public-bind",
        action="store_true",
        default=os.environ.get("EMU5G_ALLOW_PUBLIC_BIND", "").lower() in ("1", "true", "yes"),
        help="Explicitly allow binding to non-loopback interfaces (e.g. 0.0.0.0 in cloud containers)",
    )
    args = parser.parse_args()

    clock = LocalClock()
    collector_host = "127.0.0.1" if args.allow_public_bind else args.host
    collector = CollectorServer(host=collector_host, port=args.collector_port)
    collector.start()

    enable_live = not args.no_live_nodes
    app = EmuWebApp(
        host=args.host,
        port=args.port,
        collector=collector,
        clock=clock,
        enable_live_nodes=enable_live,
        air_host=args.air_host,
        air_port=args.air_port if enable_live else None,
        amf_ip=args.amf_ip,
        amf_port=args.amf_port if enable_live else None,
        init_default_cells=not enable_live,
        allow_public_bind=args.allow_public_bind,
    )
    app.start()

    print(f"Emu5G Collector listening on TCP {args.host}:{args.collector_port}")
    print(f"Emu5G Web Dashboard running at http://{args.host}:{args.port} (live_nodes={enable_live})")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping Emu5G Web & Collector...")
        app.stop()
        collector.stop()
        clock.close()


if __name__ == "__main__":
    main()
