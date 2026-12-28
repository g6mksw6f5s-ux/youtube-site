#!/usr/bin/env python3
"""YouTube-like gateway in front of Invidious, plus a manual VPN page."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


STATIC_DIR = Path(__file__).resolve().parent / "static"
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "accept-encoding",
    "content-length",
}


class Gateway(BaseHTTPRequestHandler):
    invidious_host = "127.0.0.1"
    invidious_port = 3001
    mihomo_url = "http://127.0.0.1:19090"
    socks_port = 17891
    http_port = 17890
    root = Path(__file__).resolve().parent.parent
    mihomo_bin = "/opt/homebrew/bin/mihomo"
    subscribe_lock = threading.Lock()

    def log_message(self, fmt: str, *args) -> None:
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def do_GET(self) -> None:
        self.route()

    def do_POST(self) -> None:
        self.route()

    def do_HEAD(self) -> None:
        self.route()

    def do_PUT(self) -> None:
        self.route()

    def do_DELETE(self) -> None:
        self.route()

    def do_PATCH(self) -> None:
        self.route()

    def do_OPTIONS(self) -> None:
        self.route()

    def route(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/vpn":
            self.send_file(STATIC_DIR / "vpn.html", "text/html; charset=utf-8")
            return
        if path.startswith("/__ui/"):
            name = path[len("/__ui/") :]
            target = (STATIC_DIR / name).resolve()
            if STATIC_DIR not in target.parents and target != STATIC_DIR:
                self.send_error(404)
                return
            self.send_file(target)
            return
        if path.startswith("/__vpn/"):
            self.handle_vpn(path)
            return
        self.proxy()

    def send_file(self, path: Path, content_type: str | None = None) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        ctype = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def send_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def mihomo(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        timeout: int = 8,
    ) -> dict | list | None:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.mihomo_url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if not body:
                return None
            return json.loads(body.decode("utf-8"))

    def subscription_state(self) -> dict:
        path = self.root / ".secrets" / "subscription.json"
        if not path.exists():
            return {"subscribed": False, "host": "", "server_count": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {"subscribed": False, "host": "", "server_count": 0}
        return {
            "subscribed": bool(data.get("subscribed")),
            "verified": bool(data.get("verified")),
            "host": str(data.get("host") or ""),
            "server_count": int(data.get("server_count") or 0),
            "reachable_count": int(data.get("reachable_count") or 0),
            "error": str(data.get("error") or ""),
        }

    def vpn_status(self) -> dict:
        state = self.subscription_state()
        subscribed = bool(state.get("subscribed")) and bool(state.get("verified"))
        mode = ""
        current = ""
        global_now = ""
        try:
            configs = self.mihomo("GET", "/configs") or {}
            group = self.mihomo("GET", "/proxies/VPN") or {}
            global_group = self.mihomo("GET", "/proxies/GLOBAL") or {}
            mode = str(configs.get("mode") or "")
            current = str(group.get("now") or "")
            global_now = str(global_group.get("now") or "")
        except Exception:
            pass
        connected = (
            subscribed
            and mode.lower() == "global"
            and global_now == "VPN"
            and bool(current)
            and current != "DIRECT"
        )
        ip = ""
        if connected:
            ip = self.public_ip()
        return {
            "subscribed": subscribed,
            "verified": bool(state.get("verified")),
            "host": state.get("host") or "",
            "server_count": state.get("server_count") or 0,
            "reachable_count": state.get("reachable_count") or 0,
            "subscription_error": state.get("error") or "",
            "connected": connected,
            "mode": mode,
            "current": current if subscribed else "",
            "ip": ip,
        }

    def public_ip(self) -> str:
        try:
            result = subprocess.run(
                [
                    "curl",
                    "-fsS",
                    "-m",
                    "6",
                    "--socks5-hostname",
                    f"127.0.0.1:{self.socks_port}",
                    "https://api.ipify.org",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            return (result.stdout or "").strip()
        except Exception:
            return ""

    def write_subscription_state(self, updates: dict) -> dict:
        path = self.root / ".secrets" / "subscription.json"
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data.update(updates)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
        return data

    def measure_delays(self) -> dict[str, int]:
        delays: dict[str, int] = {}
        test_url = urllib.parse.quote("https://www.gstatic.com/generate_204", safe="")
        try:
            data = self.mihomo(
                "GET",
                f"/group/VPN/delay?timeout=5000&url={test_url}",
                timeout=60,
            )
            if isinstance(data, dict):
                for name, value in data.items():
                    if isinstance(value, int) and value > 0:
                        delays[str(name)] = value
        except Exception:
            pass
        try:
            group = self.mihomo("GET", "/proxies/VPN") or {}
            names = [str(name) for name in (group.get("all") or []) if name != "DIRECT"]
        except Exception:
            names = []
        missing = [name for name in names if name not in delays]
        if delays and not missing:
            return delays
        for name in missing or names:
            encoded = urllib.parse.quote(name, safe="")
            try:
                data = self.mihomo(
                    "GET",
                    f"/proxies/{encoded}/delay?timeout=5000&url={test_url}",
                    timeout=8,
                )
            except Exception:
                continue
            if isinstance(data, dict):
                value = data.get("delay")
                if isinstance(value, int) and value > 0:
                    delays[name] = value
        if delays:
            return delays
        try:
            proxies = self.mihomo("GET", "/proxies") or {}
            for name, info in (proxies.get("proxies") or {}).items():
                history = info.get("history") or []
                if not history:
                    continue
                value = history[-1].get("delay")
                if isinstance(value, int) and value > 0:
                    delays[str(name)] = value
        except Exception:
            pass
        return delays

    def vpn_servers(self, measure: bool = True) -> dict:
        state = self.subscription_state()
        if not (state.get("subscribed") and state.get("verified")):
            return {"current": "", "servers": []}
        group = self.mihomo("GET", "/proxies/VPN") or {}
        current = str(group.get("now") or "")
        delays = self.measure_delays() if measure else {}
        servers = []
        for name in group.get("all") or []:
            if name == "DIRECT":
                continue
            servers.append({"name": name, "delay": delays.get(name)})
        servers.sort(key=lambda item: (item["delay"] is None, item["delay"] or 0, item["name"]))
        return {"current": current, "servers": servers}

    def verify_subscription(self) -> dict:
        url_path = self.root / ".secrets" / "subscription.url"
        env_url = ""
        env_path = self.root / ".env"
        if url_path.exists():
            env_url = url_path.read_text(encoding="utf-8").strip()
        elif env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("VPN_SUB_URL="):
                    env_url = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        if not env_url:
            self.write_subscription_state(
                {"subscribed": False, "verified": False, "error": "Подписка не добавлена"}
            )
            return self.vpn_status()

        cmd = [
            sys.executable,
            str(self.root / "scripts" / "prepare_vpn.py"),
            "--root",
            str(self.root),
            "--socks-port",
            str(self.socks_port),
            "--http-port",
            str(self.http_port),
            "--activate",
        ]
        env = os.environ.copy()
        env["VPN_SUBSCRIBE_URL"] = env_url
        result = subprocess.run(cmd, check=False, capture_output=True, text=True, env=env)
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "Подписка не ответила").strip()
            self.write_subscription_state(
                {"subscribed": False, "verified": False, "reachable_count": 0, "error": message}
            )
            raise RuntimeError(message)

        self.restart_mihomo()
        delays = self.measure_delays()
        reachable = len(delays)
        if reachable <= 0:
            self.write_subscription_state(
                {
                    "subscribed": True,
                    "verified": False,
                    "reachable_count": 0,
                    "error": "Подписка ответила, но ни один сервер не подтвердил соединение",
                }
            )
            raise RuntimeError("Подписка ответила, но ни один сервер не подтвердил соединение")

        self.write_subscription_state(
            {
                "subscribed": True,
                "verified": True,
                "reachable_count": reachable,
                "error": "",
            }
        )
        try:
            self.route_direct()
        except Exception:
            pass
        return self.vpn_status()

    def restart_mihomo(self) -> None:
        runtime = self.root / "runtime"
        secrets = self.root / ".secrets"
        runtime.mkdir(parents=True, exist_ok=True)
        pidfile = runtime / "mihomo.pid"
        if pidfile.exists():
            try:
                old_pid = int(pidfile.read_text(encoding="utf-8").strip())
                os.kill(old_pid, 15)
            except Exception:
                pass
            time.sleep(1)
        log = open(runtime / "mihomo.log", "ab")
        proc = subprocess.Popen(
            [self.mihomo_bin, "-f", str(secrets / "mihomo.json")],
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        pidfile.write_text(str(proc.pid) + "\n", encoding="utf-8")
        for _ in range(40):
            try:
                self.mihomo("GET", "/configs")
                return
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("VPN-клиент не перезапустился")

    def route_vpn(self, name: str = "") -> None:
        self.mihomo("PATCH", "/configs", {"mode": "global"})
        try:
            self.mihomo("PUT", "/proxies/GLOBAL", {"name": "VPN"})
        except Exception:
            pass
        if name:
            self.mihomo("PUT", "/proxies/VPN", {"name": name})
            group = self.mihomo("GET", "/proxies/VPN") or {}
            if str(group.get("now") or "") != name:
                raise RuntimeError("Не удалось выбрать сервер")

    def route_direct(self) -> None:
        try:
            self.mihomo("PUT", "/proxies/GLOBAL", {"name": "DIRECT"})
        except Exception:
            pass
        self.mihomo("PATCH", "/configs", {"mode": "direct"})

    def activate_subscription(self, url: str) -> dict:
        cmd = [
            sys.executable,
            str(self.root / "scripts" / "prepare_vpn.py"),
            "--root",
            str(self.root),
            "--socks-port",
            str(self.socks_port),
            "--http-port",
            str(self.http_port),
            "--activate",
        ]
        env = os.environ.copy()
        env["VPN_SUBSCRIBE_URL"] = url
        result = subprocess.run(cmd, check=False, capture_output=True, text=True, env=env)
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "Не удалось активировать подписку").strip()
            raise RuntimeError(message)
        return self.verify_subscription()

    def handle_vpn(self, path: str) -> None:
        try:
            if path == "/__vpn/status" and self.command == "GET":
                self.send_json(self.vpn_status())
                return
            if path == "/__vpn/servers" and self.command == "GET":
                self.send_json(self.vpn_servers())
                return
            if path == "/__vpn/verify" and self.command == "POST":
                if not self.subscribe_lock.acquire(blocking=False):
                    self.send_json({"error": "Проверка подписки уже выполняется"}, 409)
                    return
                try:
                    self.send_json(self.verify_subscription())
                except Exception as exc:
                    self.send_json({"error": str(exc)}, 400)
                finally:
                    self.subscribe_lock.release()
                return
            if path == "/__vpn/subscribe" and self.command == "POST":
                body = self.read_json()
                url = str(body.get("url") or "").strip()
                if not url:
                    self.send_json({"error": "Вставьте ссылку подписки"}, 400)
                    return
                if not self.subscribe_lock.acquire(blocking=False):
                    self.send_json({"error": "Подписка уже добавляется"}, 409)
                    return
                try:
                    self.send_json(self.activate_subscription(url))
                except Exception as exc:
                    self.send_json({"error": str(exc)}, 400)
                finally:
                    self.subscribe_lock.release()
                return
            if path == "/__vpn/connect" and self.command == "POST":
                state = self.subscription_state()
                if not (state.get("subscribed") and state.get("verified")):
                    self.send_json({"error": "Сначала дождитесь ответа от подписки"}, 403)
                    return
                body = self.read_json()
                name = str(body.get("name") or "").strip()
                self.route_vpn(name)
                status = self.vpn_status()
                if not status.get("ip"):
                    self.route_direct()
                    self.send_json({"error": "Сервер не подтвердил соединение"}, 502)
                    return
                self.send_json(status)
                return
            if path == "/__vpn/disconnect" and self.command == "POST":
                self.route_direct()
                self.send_json(self.vpn_status())
                return
            self.send_json({"error": "unknown vpn endpoint"}, 404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 502)

    def proxy(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else None
        conn = HTTPConnection(self.invidious_host, self.invidious_port, timeout=60)
        headers = {}
        for key, value in self.headers.items():
            if key.lower() not in HOP_BY_HOP:
                headers[key] = value
        headers["Host"] = f"{self.invidious_host}:{self.invidious_port}"
        headers["Accept-Encoding"] = "identity"
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except Exception:
            self.send_error(502, "Invidious unavailable")
            return

        content_type = resp.getheader("Content-Type") or ""
        inject = (
            resp.status == 200
            and "text/html" in content_type.lower()
            and self.command != "HEAD"
        )
        payload = resp.read() if inject else None

        self.send_response(resp.status, resp.reason)
        for key, value in resp.getheaders():
            if key.lower() in HOP_BY_HOP or key.lower() == "content-length":
                continue
            if inject and key.lower() == "content-security-policy":
                continue
            self.send_header(key, value)

        if inject and payload is not None:
            html = payload.decode("utf-8", "replace")
            snippet = (
                '<link rel="stylesheet" href="/__ui/youtube.css">'
                '<script src="/__ui/app.js" defer></script>'
            )
            if "</head>" in html:
                html = html.replace("</head>", snippet + "</head>", 1)
            else:
                html = snippet + html
            out = html.encode("utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
                "manifest-src 'self'; media-src 'self' blob: data:; child-src 'self' blob:; "
                "frame-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(out)
        else:
            length_header = resp.getheader("Content-Length")
            if length_header:
                self.send_header("Content-Length", length_header)
            self.end_headers()
            if self.command != "HEAD":
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--invidious-host", default="127.0.0.1")
    parser.add_argument("--invidious-port", type=int, default=3001)
    parser.add_argument("--mihomo-url", default="http://127.0.0.1:19090")
    parser.add_argument("--socks-port", type=int, default=17891)
    parser.add_argument("--http-port", type=int, default=17890)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--mihomo-bin", default="/opt/homebrew/bin/mihomo")
    args = parser.parse_args()

    Gateway.invidious_host = args.invidious_host
    Gateway.invidious_port = args.invidious_port
    Gateway.mihomo_url = args.mihomo_url.rstrip("/")
    Gateway.socks_port = args.socks_port
    Gateway.http_port = args.http_port
    Gateway.root = Path(args.root)
    Gateway.mihomo_bin = args.mihomo_bin

    server = ThreadingHTTPServer((args.host, args.port), Gateway)
    print(f"Gateway listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
