"""Entrypoint to launch Emu5G Collector and Web Dashboard together."""

import sys
import time

from emu5g.collector.collector import CollectorServer
from emu5g.web.app import EmuWebApp


def main() -> None:
    collector = CollectorServer(host="127.0.0.100", port=9999)
    collector.start()

    app = EmuWebApp(host="127.0.0.100", port=8080, collector=collector)
    app.start()

    print("Emu5G Collector listening on TCP 127.0.0.100:9999")
    print("Emu5G Web Dashboard running at http://127.0.0.100:8080")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping Emu5G Web & Collector...")
        app.stop()
        collector.stop()


if __name__ == "__main__":
    main()
