#!/usr/bin/env python3
"""CyberDeckOS — TUI-driven application launcher for cyberdeck hardware."""

import argparse
import logging
import sys

from .app import CyberDeckApp
from .config import config_path_resolver


def main() -> int:
    """Parse CLI arguments and run the CyberDeckOS application."""
    parser = argparse.ArgumentParser(
        description="CyberDeckOS — TUI-driven launcher for cyberdeck hardware",
    )
    parser.add_argument(
        "--config",
        default=None,
        help=(
            "Path to cyberdeck.yaml. If omitted, resolves $CYBERDECK_CONFIG, "
            "then ~/.config/cyberdeck/cyberdeck.yaml, then /etc/cyberdeck/cyberdeck.yaml"
        ),
    )
    parser.add_argument(
        "--windowed",
        action="store_true",
        default=False,
        help="Run in windowed mode for development (no fullscreen)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=False,
        help="Enable debug logging",
    )
    args = parser.parse_args()

    if args.debug:
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s %(levelname)-8s %(name)s %(message)s",
        )
    else:
        logging.basicConfig(level=logging.WARNING)

    config_path = args.config or str(config_path_resolver())
    app = CyberDeckApp(config_path=config_path, windowed=args.windowed)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
