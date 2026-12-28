#!/usr/bin/env python3
"""Activate a VPN subscription for this device and write Mihomo config."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def read_env_url(env_path: Path) -> str:
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("VPN_SUB_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def read_saved_url(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def write_secret(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)


def write_state(path: Path, payload: dict) -> None:
    write_secret(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def mask_host(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host


def friendly_error(message: str) -> str:
    text = (message or "").strip()
    lower = text.lower()
    if "device limit" in lower or "max-devices" in lower:
        return "Лимит устройств подписки исчерпан. Удалите старое устройство у провайдера и попробуйте снова."
    if "no usable vpn servers" in lower:
        return "Устройство не подключено к подписке: серверы недоступны."
    if "http 404" in lower or "http 401" in lower or "http 403" in lower:
        return "Не удалось получить подписку. Проверьте ссылку."
    if "subscription request failed" in lower:
        return "Не удалось связаться с сервером подписки."
    return text or "Не удалось активировать подписку"


def validate_url(url: str) -> str:
    value = url.strip()
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        die("Нужна полная https-ссылка подписки")
    if len(value) > 2000:
        die("Ссылка подписки слишком длинная")
    return value


def run_builder(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "build_vpn_config.py"), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--url", default="")
    parser.add_argument("--socks-port", type=int, default=17891)
    parser.add_argument("--http-port", type=int, default=17890)
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--allow-empty", action="store_true")
    args = parser.parse_args()

    root = Path(args.root)
    secrets = root / ".secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    os.chmod(secrets, 0o700)

    saved_url_path = secrets / "subscription.url"
    state_path = secrets / "subscription.json"
    config_path = secrets / "mihomo.json"
    tmp_path = secrets / "mihomo.json.tmp"

    url = (
        args.url.strip()
        or os.environ.get("VPN_SUBSCRIBE_URL", "").strip()
        or read_saved_url(saved_url_path)
        or read_env_url(root / ".env")
    )
    if url:
        url = validate_url(url)

    builder_common = [
        "--hwid-file",
        str(secrets / "hwid"),
        "--hwid",
        os.environ.get("VPN_HWID", ""),
        "--socks-port",
        str(args.socks_port),
        "--http-port",
        str(args.http_port),
    ]

    if not url:
        if not args.allow_empty:
            die("Подписка не добавлена")
        result = run_builder(root, ["--empty", "--out", str(config_path), *builder_common])
        if result.returncode != 0:
            die(result.stderr.strip() or "Не удалось подготовить пустой VPN-конфиг")
        write_state(
            state_path,
            {
                "subscribed": False,
                "host": "",
                "server_count": 0,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        print(json.dumps({"subscribed": False, "server_count": 0}, ensure_ascii=False))
        return

    result = run_builder(
        root,
        ["--url", url, "--out", str(tmp_path), *builder_common],
    )
    if result.returncode != 0:
        if tmp_path.exists():
            tmp_path.unlink()
        message = friendly_error(result.stderr or result.stdout or "")
        if args.allow_empty and not args.activate:
            empty = run_builder(root, ["--empty", "--out", str(config_path), *builder_common])
            if empty.returncode != 0:
                die(empty.stderr.strip() or message)
            write_state(
                state_path,
                {
                    "subscribed": False,
                    "host": mask_host(url),
                    "server_count": 0,
                    "error": message,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            print(json.dumps({"subscribed": False, "server_count": 0, "error": message}, ensure_ascii=False))
            return
        die(message)

    tmp_path.replace(config_path)
    os.chmod(config_path, 0o600)
    write_secret(saved_url_path, url + "\n")

    server_count = 0
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        server_count = len(config.get("proxies") or [])
    except Exception:
        server_count = 0

    write_state(
        state_path,
        {
            "subscribed": True,
            "verified": False,
            "host": mask_host(url),
            "server_count": server_count,
            "reachable_count": 0,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    print(
        json.dumps(
            {"subscribed": True, "host": mask_host(url), "server_count": server_count},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
