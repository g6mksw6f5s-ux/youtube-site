#!/usr/bin/env python3
"""Fetch a subscription from any common VPN provider and write a Mihomo config."""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
if VENDOR.exists():
    sys.path.insert(0, str(VENDOR))

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


PLACEHOLDER_HOSTS = {"0.0.0.0", "127.0.0.1", "203.0.113.1", "::", "::1"}
HWID_RE = re.compile(r"^[a-zA-Z0-9=-]{10,64}$")
SHARE_SCHEMES = (
    "vless://",
    "vmess://",
    "trojan://",
    "ss://",
    "ssr://",
    "hysteria2://",
    "hy2://",
    "hysteria://",
    "tuic://",
)
FETCH_PROFILES = (
    {"User-Agent": "clash-meta"},
    {"User-Agent": "mihomo"},
    {"User-Agent": "ClashMeta"},
    {"User-Agent": "clash-verge/v2.2.3"},
    {"User-Agent": "clash"},
    {"User-Agent": "v2rayN/6.45"},
    {"User-Agent": "v2rayNG/1.9.16"},
    {"User-Agent": "Shadowrocket/1993"},
    {
        "User-Agent": "INCY/1.2.0",
        "x-device-os": "macOS",
        "x-ver-os": "15.5",
        "x-device-model": "Mac",
    },
)
SOURCE_RANK = {"clash": 4, "share": 3, "sip008": 2, "xray": 1}
XHTTP_EXTRA_MAP = {
    "headers": "headers",
    "noGRPCHeader": "no-grpc-header",
    "scMaxBufferedPosts": "sc-max-buffered-posts",
    "scMaxEachPostBytes": "sc-max-each-post-bytes",
    "scMinPostsIntervalMs": "sc-min-posts-interval-ms",
    "seqKey": "seq-key",
    "seqPlacement": "seq-placement",
    "serverMaxHeaderBytes": "server-max-header-bytes",
    "sessionIDKey": "session-key",
    "sessionIDPlacement": "session-placement",
    "sessionKey": "session-key",
    "sessionPlacement": "session-placement",
    "uplinkDataKey": "uplink-data-key",
    "uplinkDataPlacement": "uplink-data-placement",
    "uplinkHTTPMethod": "uplink-http-method",
    "xPaddingBytes": "x-padding-bytes",
    "xPaddingHeader": "x-padding-header",
    "xPaddingKey": "x-padding-key",
    "xPaddingMethod": "x-padding-method",
    "xPaddingObfsMode": "x-padding-obfs-mode",
    "xPaddingPlacement": "x-padding-placement",
}


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def load_or_create_hwid(path: Path, explicit: str | None) -> str:
    if explicit:
        hwid = explicit.strip()
    elif path.exists():
        hwid = path.read_text(encoding="utf-8").strip()
    else:
        hwid = base64.urlsafe_b64encode(os.urandom(18)).decode("ascii").rstrip("=")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(hwid + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
    if not HWID_RE.match(hwid):
        die(f"HWID must match {HWID_RE.pattern}")
    return hwid


def decode_http_body(raw: bytes) -> str:
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace").strip()


def fetch_url(url: str, headers: dict[str, str]) -> tuple[str, dict[str, str]]:
    req = urllib.request.Request(url, headers=headers)
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
        body = decode_http_body(resp.read())
        resp_headers = {k.lower(): v for k, v in resp.headers.items()}
    return body, resp_headers


def fetch_subscription_candidates(url: str, hwid: str) -> list[tuple[str, dict[str, str]]]:
    results: list[tuple[str, dict[str, str]]] = []
    errors: list[str] = []
    for profile in FETCH_PROFILES:
        headers = {"Accept": "*/*", "x-hwid": hwid, **profile}
        try:
            body, resp_headers = fetch_url(url, headers)
        except urllib.error.HTTPError as exc:
            errors.append(f"HTTP {exc.code}")
            continue
        except urllib.error.URLError as exc:
            errors.append(str(exc.reason))
            continue
        except TimeoutError:
            errors.append("timeout")
            continue
        except OSError as exc:
            errors.append(str(exc))
            continue
        if body:
            results.append((body, resp_headers))
    if not results:
        die("Subscription request failed: " + (errors[-1] if errors else "empty response"))
    return results


def decode_body(body: str) -> str:
    stripped = body.lstrip()
    if (
        stripped.startswith("{")
        or stripped.startswith("[")
        or "proxies:" in body
        or "proxy-providers:" in body
        or any(scheme in body for scheme in SHARE_SCHEMES)
    ):
        return body
    compact = re.sub(r"\s+", "", body)
    pad = compact + "=" * ((4 - len(compact) % 4) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            decoded = decoder(pad).decode("utf-8", "replace")
        except Exception:
            continue
        if decoded.strip():
            return decoded
    return body


def query_params(query: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(query, keep_blank_values=True).items()}


def b64decode_text(value: str) -> str:
    compact = re.sub(r"\s+", "", value)
    pad = compact + "=" * ((4 - len(compact) % 4) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            return decoder(pad).decode("utf-8", "replace")
        except Exception:
            continue
    return ""


def alpn_param(value) -> str:
    if isinstance(value, list):
        return ",".join(str(item).strip() for item in value if str(item).strip())
    return str(value or "").strip()


def xray_xhttp_params(stream: dict) -> dict[str, str]:
    xhttp = stream.get("xhttpSettings") or {}
    extra = xhttp.get("extra") if isinstance(xhttp.get("extra"), dict) else {}
    params = {
        "path": xhttp.get("path") or extra.get("path") or "/",
        "host": xhttp.get("host") or extra.get("host") or "",
        "mode": xhttp.get("mode") or extra.get("mode") or "auto",
    }
    mapped = {}
    for src, dest in XHTTP_EXTRA_MAP.items():
        if src in extra:
            mapped[dest] = extra[src]
        elif src in xhttp:
            mapped[dest] = xhttp[src]
    if mapped:
        params["xhttp-extra"] = json.dumps(mapped, ensure_ascii=False)
    return params


def primary_outbounds(config: dict) -> list[dict]:
    outbounds = [item for item in (config.get("outbounds") or []) if isinstance(item, dict)]
    real = [
        item
        for item in outbounds
        if str(item.get("protocol") or "").lower() in {"vless", "vmess", "trojan", "shadowsocks", "hysteria", "hysteria2"}
    ]
    if not real:
        return []
    tagged = [item for item in real if str(item.get("tag") or "") in {"proxy", "PROXY"}]
    return tagged or real[:1]


def parse_xray_json(text: str) -> list[dict]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    configs = payload if isinstance(payload, list) else [payload]
    nodes: list[dict] = []
    for config in configs:
        if not isinstance(config, dict):
            continue
        remarks = str(config.get("remarks") or config.get("remark") or "").strip()
        for outbound in primary_outbounds(config):
            protocol = str(outbound.get("protocol") or "").lower()
            stream = outbound.get("streamSettings") or {}
            if protocol == "vless":
                vnext = ((outbound.get("settings") or {}).get("vnext") or [{}])[0]
                users = (vnext.get("users") or [{}])[0]
                host = vnext.get("address")
                port = vnext.get("port")
                if not host or not port:
                    continue
                network = stream.get("network") or "tcp"
                security = stream.get("security") or "none"
                reality = stream.get("realitySettings") or {}
                tls = stream.get("tlsSettings") or {}
                params = {
                    "type": network,
                    "security": security,
                    "sni": reality.get("serverName") or tls.get("serverName") or "",
                    "fp": reality.get("fingerprint") or tls.get("fingerprint") or "chrome",
                    "pbk": reality.get("publicKey") or "",
                    "sid": reality.get("shortId") or "",
                    "flow": users.get("flow") or "",
                    "alpn": alpn_param(reality.get("alpn") or tls.get("alpn")),
                }
                if network == "grpc":
                    params["serviceName"] = (stream.get("grpcSettings") or {}).get("serviceName") or ""
                elif network == "ws":
                    ws = stream.get("wsSettings") or {}
                    params["path"] = ws.get("path") or "/"
                    params["host"] = (ws.get("headers") or {}).get("Host") or ws.get("host") or ""
                elif network == "xhttp":
                    params.update(xray_xhttp_params(stream))
                nodes.append(
                    {
                        "kind": "vless",
                        "name": remarks or outbound.get("tag") or f"{host}:{port}",
                        "uuid": users.get("id") or "",
                        "server": host,
                        "port": int(port),
                        "params": params,
                    }
                )
            elif protocol in {"hysteria", "hysteria2"}:
                settings = outbound.get("settings") or {}
                host = settings.get("address") or settings.get("server")
                port = settings.get("port")
                if not host or not port:
                    continue
                hysteria = stream.get("hysteriaSettings") or {}
                tls = stream.get("tlsSettings") or {}
                nodes.append(
                    {
                        "kind": "hysteria2",
                        "name": remarks or outbound.get("tag") or f"{host}:{port}",
                        "password": hysteria.get("auth") or settings.get("auth") or "",
                        "server": host,
                        "port": int(port),
                        "params": {
                            "sni": tls.get("serverName") or host,
                            "insecure": "1" if tls.get("allowInsecure") else "0",
                        },
                    }
                )
            elif protocol == "vmess":
                vnext = ((outbound.get("settings") or {}).get("vnext") or [{}])[0]
                users = (vnext.get("users") or [{}])[0]
                host = vnext.get("address")
                port = vnext.get("port")
                if not host or not port:
                    continue
                tls = stream.get("tlsSettings") or {}
                network = stream.get("network") or "tcp"
                ws = stream.get("wsSettings") or {}
                nodes.append(
                    {
                        "kind": "vmess",
                        "name": remarks or outbound.get("tag") or f"{host}:{port}",
                        "uuid": users.get("id") or "",
                        "server": host,
                        "port": int(port),
                        "params": {
                            "aid": str(users.get("alterId") or 0),
                            "scy": str(users.get("security") or "auto"),
                            "net": network,
                            "host": (ws.get("headers") or {}).get("Host") or ws.get("host") or "",
                            "path": ws.get("path") or "/",
                            "tls": "tls" if (stream.get("security") or "") == "tls" else "",
                            "sni": tls.get("serverName") or "",
                        },
                    }
                )
            elif protocol in {"shadowsocks", "ss"}:
                servers = ((outbound.get("settings") or {}).get("servers") or [{}])[0]
                host = servers.get("address")
                port = servers.get("port")
                if not host or not port:
                    continue
                nodes.append(
                    {
                        "kind": "ss",
                        "name": remarks or outbound.get("tag") or f"{host}:{port}",
                        "server": host,
                        "port": int(port),
                        "cipher": servers.get("method") or "aes-256-gcm",
                        "password": servers.get("password") or "",
                    }
                )
            elif protocol == "trojan":
                servers = ((outbound.get("settings") or {}).get("servers") or [{}])[0]
                host = servers.get("address")
                port = servers.get("port")
                if not host or not port:
                    continue
                tls = stream.get("tlsSettings") or {}
                nodes.append(
                    {
                        "kind": "trojan",
                        "name": remarks or outbound.get("tag") or f"{host}:{port}",
                        "password": servers.get("password") or "",
                        "server": host,
                        "port": int(port),
                        "params": {
                            "sni": tls.get("serverName") or host,
                            "type": stream.get("network") or "tcp",
                        },
                    }
                )
    return nodes


def parse_sip008(text: str) -> list[dict]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    servers = []
    if isinstance(payload, dict):
        servers = payload.get("servers") or []
    proxies = []
    for item in servers:
        if not isinstance(item, dict):
            continue
        host = item.get("server")
        port = item.get("server_port") or item.get("port")
        if not host or not port:
            continue
        proxies.append(
            {
                "name": item.get("remarks") or item.get("name") or f"{host}:{port}",
                "type": "ss",
                "server": host,
                "port": int(port),
                "cipher": item.get("method") or item.get("cipher") or "aes-256-gcm",
                "password": item.get("password") or "",
                "udp": True,
            }
        )
    return proxies


def clash_proxy_ok(proxy: dict) -> bool:
    return bool(proxy.get("name") and proxy.get("type") and proxy.get("server") and proxy.get("port"))


def parse_clash_payload(text: str, headers_fetch=None) -> list[dict]:
    payload = None
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
    elif yaml is not None and ("proxies:" in text or "proxy-providers:" in text):
        try:
            payload = yaml.safe_load(text)
        except Exception:
            payload = None
    if isinstance(payload, list):
        proxies = []
        for item in payload:
            if isinstance(item, dict) and clash_proxy_ok(item):
                proxy = dict(item)
                proxy["port"] = int(proxy["port"])
                proxies.append(proxy)
        return proxies
    if not isinstance(payload, dict):
        return []

    proxies: list[dict] = []
    for item in payload.get("proxies") or []:
        if isinstance(item, dict) and clash_proxy_ok(item):
            proxy = dict(item)
            proxy["port"] = int(proxy["port"])
            proxies.append(proxy)

    providers = payload.get("proxy-providers") or {}
    if isinstance(providers, dict) and headers_fetch is not None:
        for provider in list(providers.values())[:5]:
            if not isinstance(provider, dict):
                continue
            provider_url = str(provider.get("url") or "").strip()
            if not provider_url.startswith("https://"):
                continue
            try:
                body, _ = headers_fetch(provider_url)
            except Exception:
                continue
            proxies.extend(parse_clash_payload(decode_body(body), headers_fetch=None))
            proxies.extend(share_links_to_proxies(decode_body(body)))
    return proxies


def parse_vless(link: str) -> dict | None:
    parsed = urlparse(link.strip())
    if parsed.scheme.lower() != "vless" or not parsed.hostname or not parsed.port:
        return None
    return {
        "kind": "vless",
        "name": unquote(parsed.fragment).strip() or f"{parsed.hostname}:{parsed.port}",
        "uuid": unquote(parsed.username or ""),
        "server": parsed.hostname,
        "port": parsed.port,
        "params": query_params(parsed.query),
    }


def parse_hysteria2(link: str) -> dict | None:
    parsed = urlparse(link.strip())
    if parsed.scheme.lower() not in {"hysteria2", "hy2"}:
        return None
    if not parsed.hostname or not parsed.port:
        return None
    password = unquote(parsed.username or "")
    if parsed.password:
        password = f"{password}:{unquote(parsed.password)}"
    return {
        "kind": "hysteria2",
        "name": unquote(parsed.fragment).strip() or f"{parsed.hostname}:{parsed.port}",
        "password": password,
        "server": parsed.hostname,
        "port": parsed.port,
        "params": query_params(parsed.query),
    }


def parse_trojan(link: str) -> dict | None:
    parsed = urlparse(link.strip())
    if parsed.scheme.lower() != "trojan" or not parsed.hostname or not parsed.port:
        return None
    return {
        "kind": "trojan",
        "name": unquote(parsed.fragment).strip() or f"{parsed.hostname}:{parsed.port}",
        "password": unquote(parsed.username or ""),
        "server": parsed.hostname,
        "port": parsed.port,
        "params": query_params(parsed.query),
    }


def parse_vmess(link: str) -> dict | None:
    raw = link.strip()
    if not raw.lower().startswith("vmess://"):
        return None
    decoded = b64decode_text(raw[8:])
    if not decoded:
        return None
    try:
        data = json.loads(decoded)
    except json.JSONDecodeError:
        return None
    host = data.get("add") or data.get("host")
    port = data.get("port")
    if not host or not port:
        return None
    return {
        "kind": "vmess",
        "name": str(data.get("ps") or data.get("remark") or f"{host}:{port}"),
        "uuid": str(data.get("id") or ""),
        "server": host,
        "port": int(port),
        "params": {
            "aid": str(data.get("aid") or 0),
            "scy": str(data.get("scy") or "auto"),
            "net": str(data.get("net") or "tcp"),
            "type": str(data.get("type") or "none"),
            "host": str(data.get("host") or ""),
            "path": str(data.get("path") or "/"),
            "tls": str(data.get("tls") or ""),
            "sni": str(data.get("sni") or data.get("host") or ""),
        },
    }


def parse_ss(link: str) -> dict | None:
    raw = link.strip()
    if not raw.lower().startswith("ss://"):
        return None
    parsed = urlparse(raw)
    name = unquote(parsed.fragment).strip()
    userinfo = parsed.username or ""
    host = parsed.hostname
    port = parsed.port
    method = ""
    password = ""
    if host and port and userinfo:
        decoded = b64decode_text(userinfo) or unquote(userinfo)
        if ":" in decoded:
            method, password = decoded.split(":", 1)
        elif parsed.password:
            method, password = unquote(userinfo), unquote(parsed.password)
    else:
        payload = raw[5:]
        if "#" in payload:
            payload, frag = payload.split("#", 1)
            name = unquote(frag).strip()
        decoded = b64decode_text(payload)
        match = re.match(r"(.+?):(.+)@(.+):(\d+)$", decoded)
        if not match:
            return None
        method, password, host, port = match.groups()
        port = int(port)
    if not host or not port or not method:
        return None
    return {
        "kind": "ss",
        "name": name or f"{host}:{port}",
        "server": host,
        "port": int(port),
        "cipher": method,
        "password": password,
    }


def is_placeholder_proxy(proxy: dict) -> bool:
    server = str(proxy.get("server") or "")
    port = int(proxy.get("port") or 0)
    name = str(proxy.get("name") or "").lower()
    if server in PLACEHOLDER_HOSTS or port in {0, 1}:
        return True
    return any(
        token in name
        for token in (
            "app not supported",
            "лимит устройств",
            "освободите",
            "not supported",
            "устройство отключено",
            "вернуть:",
            "бот или сайт",
            "device disabled",
            "expired",
        )
    )


def mihomo_vless(node: dict) -> dict:
    params = node["params"]
    network = params.get("type", "tcp")
    security = params.get("security", "none")
    proxy: dict = {
        "name": node["name"],
        "type": "vless",
        "server": node["server"],
        "port": node["port"],
        "uuid": node["uuid"],
        "udp": True,
        "network": network,
        "tls": security in {"tls", "reality"},
        "client-fingerprint": params.get("fp", "chrome"),
    }
    if params.get("flow"):
        proxy["flow"] = params["flow"]
    sni = params.get("sni") or params.get("host")
    if sni:
        proxy["servername"] = sni
    if params.get("alpn"):
        proxy["alpn"] = [item.strip() for item in params["alpn"].split(",") if item.strip()]
    if security == "reality":
        proxy["reality-opts"] = {
            "public-key": params.get("pbk", ""),
            "short-id": params.get("sid", ""),
        }
    if network == "ws":
        ws: dict = {"path": unquote(params.get("path", "/"))}
        if params.get("host"):
            ws["headers"] = {"Host": params["host"]}
        proxy["ws-opts"] = ws
    elif network == "grpc":
        proxy["grpc-opts"] = {
            "grpc-service-name": params.get("serviceName") or params.get("service_name") or ""
        }
    elif network in {"h2", "http"}:
        proxy["network"] = "h2"
        proxy["h2-opts"] = {
            "path": unquote(params.get("path", "/")),
            "host": [params["host"]] if params.get("host") else [],
        }
    elif network == "xhttp":
        xhttp = {
            "path": unquote(params.get("path", "/")),
            "mode": params.get("mode", "auto"),
        }
        if params.get("host"):
            xhttp["host"] = params["host"]
        extra_raw = params.get("xhttp-extra") or params.get("extra") or ""
        extra = {}
        if extra_raw:
            try:
                parsed_extra = json.loads(unquote(extra_raw)) if isinstance(extra_raw, str) else extra_raw
            except json.JSONDecodeError:
                parsed_extra = {}
            if isinstance(parsed_extra, dict):
                extra = parsed_extra
        for key, value in extra.items():
            dest = XHTTP_EXTRA_MAP.get(key, key)
            if dest not in xhttp and value not in (None, ""):
                xhttp[dest] = value
        proxy["xhttp-opts"] = xhttp
    elif network == "tcp" and params.get("headerType") == "http":
        proxy["network"] = "http"
        proxy["http-opts"] = {
            "path": [unquote(params.get("path", "/"))],
            "headers": {"Host": [params["host"]]} if params.get("host") else {},
        }
    return proxy


def mihomo_hysteria2(node: dict) -> dict:
    params = node["params"]
    proxy = {
        "name": node["name"],
        "type": "hysteria2",
        "server": node["server"],
        "port": node["port"],
        "password": node["password"],
        "sni": params.get("sni") or node["server"],
        "skip-cert-verify": params.get("insecure", "0") in {"1", "true"},
    }
    if params.get("obfs"):
        proxy["obfs"] = params["obfs"]
    if params.get("obfs-password"):
        proxy["obfs-password"] = params["obfs-password"]
    return proxy


def mihomo_trojan(node: dict) -> dict:
    params = node["params"]
    proxy = {
        "name": node["name"],
        "type": "trojan",
        "server": node["server"],
        "port": node["port"],
        "password": node["password"],
        "udp": True,
        "sni": params.get("sni") or params.get("peer") or node["server"],
        "skip-cert-verify": params.get("allowInsecure", "0") in {"1", "true"},
    }
    network = params.get("type") or "tcp"
    if network == "ws":
        proxy["network"] = "ws"
        proxy["ws-opts"] = {"path": unquote(params.get("path", "/"))}
        if params.get("host"):
            proxy["ws-opts"]["headers"] = {"Host": params["host"]}
    elif network == "grpc":
        proxy["network"] = "grpc"
        proxy["grpc-opts"] = {"grpc-service-name": params.get("serviceName") or ""}
    return proxy


def mihomo_vmess(node: dict) -> dict:
    params = node["params"]
    proxy = {
        "name": node["name"],
        "type": "vmess",
        "server": node["server"],
        "port": node["port"],
        "uuid": node["uuid"],
        "alterId": int(params.get("aid") or 0),
        "cipher": params.get("scy") or "auto",
        "udp": True,
        "tls": params.get("tls") in {"tls", "true", "1"},
        "network": params.get("net") or "tcp",
    }
    if params.get("sni"):
        proxy["servername"] = params["sni"]
    if proxy["network"] == "ws":
        proxy["ws-opts"] = {"path": params.get("path") or "/"}
        if params.get("host"):
            proxy["ws-opts"]["headers"] = {"Host": params["host"]}
    elif proxy["network"] == "grpc":
        proxy["grpc-opts"] = {"grpc-service-name": params.get("path") or ""}
    return proxy


def mihomo_ss(node: dict) -> dict:
    return {
        "name": node["name"],
        "type": "ss",
        "server": node["server"],
        "port": node["port"],
        "cipher": node["cipher"],
        "password": node["password"],
        "udp": True,
    }


def node_to_proxy(node: dict) -> dict | None:
    kind = node.get("kind")
    if kind == "vless":
        return mihomo_vless(node)
    if kind == "hysteria2":
        return mihomo_hysteria2(node)
    if kind == "trojan":
        return mihomo_trojan(node)
    if kind == "vmess":
        return mihomo_vmess(node)
    if kind == "ss":
        return mihomo_ss(node)
    return None


def parse_share_nodes(text: str) -> list[dict]:
    nodes = []
    chunks = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "://" in line and not line.lower().startswith(SHARE_SCHEMES):
            chunks.extend(part for part in line.split() if "://" in part)
        else:
            chunks.append(line)
    for line in chunks:
        node = (
            parse_vless(line)
            or parse_hysteria2(line)
            or parse_trojan(line)
            or parse_vmess(line)
            or parse_ss(line)
        )
        if node:
            nodes.append(node)
    return nodes


def share_links_to_proxies(text: str) -> list[dict]:
    proxies = []
    for node in parse_share_nodes(text):
        proxy = node_to_proxy(node)
        if proxy:
            proxies.append(proxy)
    return proxies


def usable_proxies(proxies: list[dict]) -> list[dict]:
    return [proxy for proxy in proxies if clash_proxy_ok(proxy) and not is_placeholder_proxy(proxy)]


def proxy_identity(proxy: dict) -> tuple:
    return (
        str(proxy.get("type") or ""),
        str(proxy.get("server") or ""),
        int(proxy.get("port") or 0),
        str(proxy.get("uuid") or proxy.get("password") or ""),
        str(proxy.get("network") or ""),
    )


def dedupe_proxies(proxies: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    unique = []
    for proxy in proxies:
        key = proxy_identity(proxy)
        if key in seen:
            continue
        seen.add(key)
        unique.append(proxy)
    return unique


def proxy_completeness(proxy: dict) -> int:
    score = 10
    if proxy.get("uuid") or proxy.get("password"):
        score += 2
    if proxy.get("tls") or proxy.get("type") in {"ss", "trojan", "hysteria2", "tuic"}:
        score += 1
    if (proxy.get("reality-opts") or {}).get("public-key"):
        score += 2
    if proxy.get("servername") or proxy.get("sni"):
        score += 1
    if proxy.get("alpn"):
        score += 3
    xhttp = proxy.get("xhttp-opts") or {}
    if isinstance(xhttp, dict) and len(xhttp) > 3:
        score += 3
    return score


def extract_proxy_candidate(body: str, headers_fetch=None) -> tuple[str, list[dict]]:
    decoded = decode_body(body)
    clash = usable_proxies(parse_clash_payload(decoded, headers_fetch=headers_fetch))
    if clash:
        return "clash", dedupe_proxies(clash)
    sip = usable_proxies(parse_sip008(decoded))
    if sip:
        return "sip008", dedupe_proxies(sip)
    share = usable_proxies(share_links_to_proxies(decoded))
    if share:
        return "share", dedupe_proxies(share)
    nodes = parse_xray_json(decoded)
    xray = usable_proxies([proxy for node in nodes if (proxy := node_to_proxy(node))])
    if xray:
        return "xray", dedupe_proxies(xray)
    return "", []


def extract_proxies(body: str, headers_fetch=None) -> list[dict]:
    return extract_proxy_candidate(body, headers_fetch=headers_fetch)[1]


def candidate_score(source: str, proxies: list[dict]) -> tuple[int, int, int]:
    return (
        sum(proxy_completeness(proxy) for proxy in proxies),
        len(proxies),
        SOURCE_RANK.get(source, 0),
    )


def unique_names(proxies: list[dict]) -> list[dict]:
    seen: dict[str, int] = {}
    for proxy in proxies:
        name = str(proxy.get("name") or "server")
        count = seen.get(name, 0) + 1
        seen[name] = count
        proxy["name"] = name if count == 1 else f"{name} {count}"
    return proxies


def write_mihomo_config(
    path: Path,
    proxies: list[dict],
    socks_port: int,
    http_port: int,
    mode: str = "direct",
) -> None:
    names = [p["name"] for p in proxies] or ["DIRECT"]
    group_type = "select"
    config = {
        "mixed-port": http_port,
        "socks-port": socks_port,
        "allow-lan": False,
        "bind-address": "127.0.0.1",
        "mode": mode if proxies else "direct",
        "log-level": "info",
        "ipv6": False,
        "external-controller": "127.0.0.1:19090",
        "dns": {
            "enable": True,
            "listen": "127.0.0.1:11053",
            "enhanced-mode": "redir-host",
            "nameserver": ["1.1.1.1", "8.8.8.8"],
        },
        "proxies": proxies,
        "proxy-groups": [
            {
                "name": "VPN",
                "type": group_type,
                "proxies": names,
            },
            {
                "name": "GLOBAL",
                "type": "select",
                "proxies": ["VPN", "DIRECT"] if proxies else ["DIRECT"],
            },
        ],
        "rules": ["MATCH,VPN"] if proxies else ["MATCH,DIRECT"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="")
    parser.add_argument("--hwid-file", required=True)
    parser.add_argument("--hwid", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--socks-port", type=int, default=17891)
    parser.add_argument("--http-port", type=int, default=17890)
    parser.add_argument("--empty", action="store_true")
    args = parser.parse_args()

    if args.empty:
        write_mihomo_config(Path(args.out), [], args.socks_port, args.http_port, mode="direct")
        print(f"Wrote empty VPN config to {args.out}")
        return

    if not args.url:
        die("Subscription URL is required")

    hwid = load_or_create_hwid(Path(args.hwid_file), args.hwid or None)
    candidates = fetch_subscription_candidates(args.url, hwid)

    if any(
        headers.get("x-hwid-max-devices-reached") == "true" or headers.get("x-hwid-limit") == "true"
        for _, headers in candidates
    ) and not any(extract_proxies(body) for body, _ in candidates):
        die(
            "VPN device limit reached. Remove an old device in the provider panel "
            "or Telegram bot, then run start.sh again."
        )

    def provider_fetch(provider_url: str) -> tuple[str, dict[str, str]]:
        return fetch_url(provider_url, {"User-Agent": "clash-meta", "Accept": "*/*", "x-hwid": hwid})

    best: list[dict] = []
    best_score = (-1, -1, -1)
    dummy_names: list[str] = []
    for body, _headers in candidates:
        source, proxies = extract_proxy_candidate(body, headers_fetch=provider_fetch)
        score = candidate_score(source, proxies)
        if proxies and score > best_score:
            best = proxies
            best_score = score
        if not proxies:
            decoded = decode_body(body)
            dummy_names.extend(
                str(node.get("name") or "")
                for node in parse_share_nodes(decoded)
            )

    if not best:
        names = ", ".join(name for name in dummy_names if name) or "empty subscription"
        die(f"No usable VPN servers in subscription: {names}")

    proxies = unique_names(best)
    write_mihomo_config(Path(args.out), proxies, args.socks_port, args.http_port)
    print(f"Wrote {len(proxies)} VPN servers to {args.out}")


if __name__ == "__main__":
    main()
