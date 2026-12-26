# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""OAuth 2.1 sign-in for remote MCP servers (MCP authorization spec).

Discovery (RFC 9728 / RFC 8414) → dynamic client registration (RFC 7591) unless a client id
is configured → browser authorization with PKCE and a loopback redirect → token refresh.
Tokens are stored in the OS keychain; ``mcp_auth.json`` in the mAgent state folder keeps the rest (and the
tokens too when no keychain is available).
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import httpx

from magent import config
from magent.core.mcp_config import McpConfigError, read_json_object, write_private_json

LOGIN_TIMEOUT_SEC = 300
_EXPIRY_MARGIN_SEC = 60
_LOCK = threading.RLock()
_LOOPBACK = ("127.0.0.1", "localhost", "::1")


class McpOAuthError(RuntimeError):
    """Sign-in failed; message is user-facing."""


# --- Token store -------------------------------------------------------------


def _store_path() -> Path:
    return config.AGENT_STATE_DIR / "mcp_auth.json"


def _load_store() -> dict[str, Any]:
    try:
        return read_json_object(_store_path())
    except McpConfigError:
        return {}


# Secrets go to the OS keychain (service "mAgent-mcp", account "<url>#<field>"); the JSON file keeps only
# metadata and lists which fields live in the keychain. Without a usable keychain they stay in the private
# file as before. Entries written by older versions are moved on first use.
_SECRET_FIELDS = ("access_token", "refresh_token", "client_secret")
_KEYRING_SERVICE = "mAgent-mcp"


def _kr_account(url: str, field: str) -> str:
    return f"{url}#{field}"


def _entry(url: str) -> dict[str, Any]:
    from magent.security import secret_store

    entry = _load_store().get(url)
    if not isinstance(entry, dict):
        return {}
    entry = dict(entry)
    for field in entry.pop("keyring", None) or []:
        if field in _SECRET_FIELDS:
            val = secret_store.get(_kr_account(url, field), _KEYRING_SERVICE)
            if val:
                entry[field] = val
    if any(entry.get(f) for f in _SECRET_FIELDS) and secret_store.available():
        stored = _load_store().get(url) or {}
        if any(stored.get(f) for f in _SECRET_FIELDS):  # old plain-file entry: move it
            _save_entry(url, entry)
    return entry


def _save_entry(url: str, entry: dict[str, Any] | None) -> None:
    from magent.security import secret_store

    with _LOCK:
        data = _load_store()
        old = data.get(url) if isinstance(data.get(url), dict) else {}
        if entry is None:
            data.pop(url, None)
            for field in old.get("keyring") or []:
                secret_store.delete(_kr_account(url, field), _KEYRING_SERVICE)
        else:
            plain = dict(entry)
            plain.pop("keyring", None)
            in_keyring = []
            for field in _SECRET_FIELDS:
                val = plain.get(field)
                if val and secret_store.set(_kr_account(url, field), str(val), _KEYRING_SERVICE):
                    plain.pop(field)
                    in_keyring.append(field)
                elif not val:
                    secret_store.delete(_kr_account(url, field), _KEYRING_SERVICE)
            if in_keyring:
                plain["keyring"] = in_keyring
            data[url] = plain
        write_private_json(_store_path(), data)


def has_login(url: str) -> bool:
    return bool(_entry(url).get("access_token"))


def logout(url: str) -> None:
    _save_entry(url, None)


class StoredTokens:
    """Token source for one server URL; refreshes when expired or rejected."""

    def __init__(self, url: str) -> None:
        self.url = url

    def access_token(self) -> str | None:
        entry = _entry(self.url)
        token = entry.get("access_token")
        expires = entry.get("expires_at")
        if token and expires and time.time() > expires - _EXPIRY_MARGIN_SEC and self.refresh(token):
            token = _entry(self.url).get("access_token")
        return token

    def refresh(self, rejected: str | None) -> bool:
        with _LOCK:
            entry = _entry(self.url)
            if entry.get("access_token") and entry["access_token"] != rejected:
                return True  # another request already refreshed it
            if not entry.get("refresh_token"):
                return False
            form = {
                "grant_type": "refresh_token",
                "refresh_token": entry["refresh_token"],
                "resource": entry.get("resource") or self.url,
            }
            try:
                with _http() as http:
                    grant = _token_request(http, entry, form)
            except (McpOAuthError, httpx.HTTPError):
                return False
            _save_entry(self.url, {**entry, **grant})
            return True


# --- HTTP helpers ------------------------------------------------------------


def _http() -> httpx.Client:
    return httpx.Client(timeout=20, follow_redirects=False, headers={"Accept": "application/json"})


def _require_safe_url(url: Any, what: str) -> str:
    """https, or http on this machine. Server-provided URLs also reach the OS browser opener."""
    parts = urlsplit(url if isinstance(url, str) else "")
    if parts.scheme == "https" and parts.hostname:
        return str(url)
    if parts.scheme == "http" and parts.hostname in _LOOPBACK:
        return str(url)
    raise McpOAuthError(f"Server announced an unsafe {what}: {str(url)[:120]!r}")


def _get_json(http: httpx.Client, url: str) -> dict[str, Any] | None:
    try:
        resp = http.get(url)
        data = resp.json() if resp.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _error_text(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        return str(data.get("error_description") or data.get("error") or data)[:300]
    return resp.text[:300]


def _token_request(
    http: httpx.Client, client: dict[str, Any], form: dict[str, str]
) -> dict[str, Any]:
    form = {**form, "client_id": client["client_id"]}
    auth = None
    secret = client.get("client_secret")
    if secret:
        if client.get("auth_method") == "client_secret_basic":
            auth = (client["client_id"], secret)
        else:
            form["client_secret"] = secret
    resp = http.post(client["token_endpoint"], data=form, auth=auth)
    if resp.status_code != 200:
        raise McpOAuthError(f"Token request refused: {_error_text(resp)}")
    try:
        data = resp.json()
        token = data["access_token"]
    except (ValueError, KeyError, TypeError) as exc:
        raise McpOAuthError("Token response had no access_token") from exc
    grant: dict[str, Any] = {"access_token": str(token), "expires_at": None}
    if data.get("expires_in"):
        grant["expires_at"] = time.time() + float(data["expires_in"])
    if data.get("refresh_token"):
        grant["refresh_token"] = str(data["refresh_token"])
    return grant


# --- Discovery ---------------------------------------------------------------


def _well_known(url: str, name: str) -> list[str]:
    """RFC 8414 style locations: with the path appended, then at the root."""
    p = urlsplit(url)
    path = p.path.rstrip("/")
    paths = [f"/.well-known/{name}{path}"] if path else []
    paths.append(f"/.well-known/{name}")
    return [urlunsplit((p.scheme, p.netloc, x, "", "")) for x in paths]


def _challenge_param(challenge: str, key: str) -> str | None:
    m = re.search(rf'\b{key}\s*=\s*(?:"([^"]*)"|([^\s,]+))', challenge or "", re.I)
    return (m.group(1) or m.group(2)) if m else None


def _covers(resource: str, url: str) -> bool:
    """The announced resource must be this server (same host, parent path)."""
    r, u = urlsplit(resource), urlsplit(url)
    if (r.scheme, r.netloc.lower()) != (u.scheme, u.netloc.lower()):
        return False
    base = r.path.rstrip("/")
    return not base or u.path == base or u.path.startswith(base + "/")


def discover(http: httpx.Client, url: str, challenge: str = "") -> dict[str, Any]:
    """Authorization server metadata plus ``resource`` and ``scope`` for this MCP server."""
    announced = _challenge_param(challenge, "resource_metadata")
    candidates = [_require_safe_url(announced, "metadata URL")] if announced else []
    candidates += _well_known(url, "oauth-protected-resource")
    resource_meta = next((m for m in (_get_json(http, c) for c in candidates) if m), {})
    resource = resource_meta.get("resource") or url
    if not isinstance(resource, str) or not _covers(resource, url):
        raise McpOAuthError(f"Sign-in metadata is for a different server: {str(resource)[:120]}")

    p = urlsplit(url)
    root = urlunsplit((p.scheme, p.netloc, "", "", ""))
    issuers = resource_meta.get("authorization_servers")
    issuer = issuers[0] if isinstance(issuers, list) and issuers else root
    issuer = _require_safe_url(issuer, "authorization server")
    locations = _well_known(issuer, "oauth-authorization-server")
    locations += _well_known(issuer, "openid-configuration")
    locations.append(issuer.rstrip("/") + "/.well-known/openid-configuration")
    meta = next(
        (m for m in (_get_json(http, c) for c in locations) if m and m.get("token_endpoint")), None
    )
    if meta is None:
        if resource_meta:
            raise McpOAuthError(f"No sign-in metadata at {issuer}")
        # 2025-03 spec servers without metadata use fixed paths.
        meta = {
            "issuer": root,
            "authorization_endpoint": f"{root}/authorize",
            "token_endpoint": f"{root}/token",
            "registration_endpoint": f"{root}/register",
        }
    _require_safe_url(meta.get("authorization_endpoint"), "authorization endpoint")
    _require_safe_url(meta.get("token_endpoint"), "token endpoint")
    scope = _challenge_param(challenge, "scope")
    if not scope and isinstance(resource_meta.get("scopes_supported"), list):
        scope = " ".join(str(s) for s in resource_meta["scopes_supported"])
    return {**meta, "resource": resource, "scope": scope or ""}


def _register(
    http: httpx.Client, meta: dict[str, Any], redirect_uri: str
) -> dict[str, Any]:
    endpoint = meta.get("registration_endpoint")
    if not endpoint:
        raise McpOAuthError(
            "This server needs a pre-registered app: create one with the provider and set "
            '"oauth": {"clientId": "…"} on the server definition.'
        )
    body = {
        "client_name": "mAgent",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if meta.get("scope"):
        body["scope"] = meta["scope"]
    resp = http.post(_require_safe_url(endpoint, "registration endpoint"), json=body)
    if resp.status_code not in (200, 201):
        raise McpOAuthError(f"Client registration refused: {_error_text(resp)}")
    try:
        data = resp.json()
        return {
            "client_id": str(data["client_id"]),
            "client_secret": data.get("client_secret"),
            "auth_method": data.get("token_endpoint_auth_method"),
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise McpOAuthError("Client registration returned no client_id") from exc


# --- Browser flow ------------------------------------------------------------

_PAGE = """<!doctype html><meta charset="utf-8"><title>mAgent</title>
<body style="font:16px system-ui;display:grid;place-items:center;height:90vh">
<p>{text} You can close this tab and return to mAgent.</p>"""


class _CallbackServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port: int, state: str) -> None:
        self.state = state
        self.params: dict[str, str] | None = None
        self.received = threading.Event()
        super().__init__(("127.0.0.1", port), _CallbackHandler)


class _CallbackHandler(BaseHTTPRequestHandler):
    server: _CallbackServer

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        # Anything without our state is not the provider's answer — keep waiting.
        ok = parts.path == "/callback" and secrets.compare_digest(
            params.get("state", "").encode(), self.server.state.encode()
        )
        text = "Not a valid sign-in response."
        if ok:
            text = "Sign-in failed." if params.get("error") else "Signed in."
        body = _PAGE.format(text=text).encode("utf-8")
        self.send_response(200 if ok else 400)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if ok and not self.server.received.is_set():
            self.server.params = params
            self.server.received.set()

    def log_message(self, format: str, *args: Any) -> None:
        pass  # the request line contains the authorization code


def login(
    url: str,
    *,
    challenge: str = "",
    oauth: dict[str, Any] | None = None,
    on_url: Callable[[str], None] | None = None,
    open_browser: Callable[[str], Any] = webbrowser.open,
    cancelled: threading.Event | None = None,
    timeout: float = LOGIN_TIMEOUT_SEC,
) -> None:
    """Run the whole sign-in; blocks until the browser answers, timeout, or cancel."""
    oauth = oauth or {}
    cancelled = cancelled or threading.Event()
    state = secrets.token_urlsafe(24)
    try:
        server = _CallbackServer(int(oauth.get("callbackPort") or 0), state)
    except (OSError, ValueError) as exc:
        raise McpOAuthError(f"Cannot open the sign-in callback port: {exc}") from exc
    threading.Thread(target=server.serve_forever, name="mcp-oauth", daemon=True).start()
    try:
        with _http() as http:
            meta = discover(http, url, challenge)
            redirect_uri = f"http://127.0.0.1:{server.server_address[1]}/callback"
            if oauth.get("clientId"):
                client: dict[str, Any] = {
                    "client_id": str(oauth["clientId"]),
                    "client_secret": oauth.get("clientSecret"),
                    "auth_method": "client_secret_post",
                }
            else:
                client = _register(http, meta, redirect_uri)
            client["token_endpoint"] = meta["token_endpoint"]
            verifier = secrets.token_urlsafe(64)
            digest = hashlib.sha256(verifier.encode("ascii")).digest()
            query = {
                "response_type": "code",
                "client_id": client["client_id"],
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii"),
                "code_challenge_method": "S256",
                "resource": meta["resource"],
            }
            scope = str(oauth.get("scope") or meta["scope"])
            if scope:
                query["scope"] = scope
            endpoint = str(meta["authorization_endpoint"])
            auth_url = endpoint + ("&" if urlsplit(endpoint).query else "?") + urlencode(query)
            if on_url:
                on_url(auth_url)
            open_browser(auth_url)

            deadline = time.monotonic() + timeout
            while not server.received.wait(0.2):
                if cancelled.is_set():
                    raise McpOAuthError("Sign-in cancelled")
                if time.monotonic() > deadline:
                    raise McpOAuthError("Sign-in timed out — try again")
            params = server.params or {}
            if params.get("error"):
                raise McpOAuthError(
                    f"Sign-in refused: {params.get('error_description') or params['error']}"
                )
            # RFC 9207: an answer from another authorization server is a mix-up attack.
            if params.get("iss") and meta.get("issuer") and params["iss"] != meta["issuer"]:
                raise McpOAuthError("Sign-in answer came from a different provider")
            if not params.get("code"):
                raise McpOAuthError("Sign-in answer had no code")
            grant = _token_request(
                http,
                client,
                {
                    "grant_type": "authorization_code",
                    "code": params["code"],
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                    "resource": meta["resource"],
                },
            )
        _save_entry(url, {**client, "resource": meta["resource"], **grant})
    except httpx.HTTPError as exc:
        raise McpOAuthError(f"Sign-in connection failed: {exc}") from exc
    finally:
        server.shutdown()
        server.server_close()
