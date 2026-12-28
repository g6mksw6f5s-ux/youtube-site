#!/usr/bin/env python3
"""Write Invidious config.yml for the local VPN-backed instance."""

from __future__ import annotations

import argparse
from pathlib import Path


TEMPLATE = """db:
  user: kemal
  password: kemal
  host: 127.0.0.1
  port: 5432
  dbname: invidious

check_tables: true

invidious_companion:
  - private_url: "http://127.0.0.1:{companion_port}/companion"

invidious_companion_key: "{companion_key}"
hmac_key: "{hmac_key}"

host_binding: 127.0.0.1
port: {invidious_port}
https_only: false

http_proxy:
  type: socks5
  host: 127.0.0.1
  port: {socks_port}

default_user_preferences:
  locale: ru
  local: true
  quality: dash
  dark_mode: dark
  default_home: Trending
  comments: ["youtube", ""]
  related_videos: true
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--hmac-key", required=True)
    parser.add_argument("--companion-key", required=True)
    parser.add_argument("--invidious-port", type=int, default=3000)
    parser.add_argument("--companion-port", type=int, default=8282)
    parser.add_argument("--socks-port", type=int, default=17891)
    args = parser.parse_args()

    if len(args.companion_key) != 16:
        raise SystemExit("companion key must be exactly 16 characters")

    path = Path(args.out)
    path.write_text(
        TEMPLATE.format(
            companion_port=args.companion_port,
            companion_key=args.companion_key,
            hmac_key=args.hmac_key,
            invidious_port=args.invidious_port,
            socks_port=args.socks_port,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
