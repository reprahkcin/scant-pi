#!/usr/bin/env python3
"""scant-pi entry point — starts the FastAPI web server."""

import argparse
import logging
import sys

import uvicorn

from scant_core.config import load_config, get_default_config


def main():
    parser = argparse.ArgumentParser(description="scant-pi scanner control server")
    parser.add_argument(
        "-c", "--config", type=str, default=None,
        help="Path to a YAML config file to load on startup"
    )
    parser.add_argument(
        "--host", type=str, default=None,
        help="Host to bind to (overrides config)"
    )
    parser.add_argument(
        "--port", type=int, default=None,
        help="Port to bind to (overrides config)"
    )
    parser.add_argument(
        "--log-level", type=str, default="info",
        choices=["debug", "info", "warning", "error"],
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # Load config before importing the app so shared state is initialized
    if args.config:
        try:
            config = load_config(args.config)
        except FileNotFoundError:
            logging.error("Config file not found: %s", args.config)
            sys.exit(1)
    else:
        config = get_default_config()

    # Apply config to the app's shared state
    from scant_web.app import reload_config
    reload_config(config)

    host = args.host or config["network"]["host"]
    port = args.port or config["network"]["port"]

    logging.info("Starting scant-pi on %s:%d", host, port)

    uvicorn.run(
        "scant_web.app:app",
        host=host,
        port=port,
        log_level=args.log_level,
    )


if __name__ == "__main__":
    main()
