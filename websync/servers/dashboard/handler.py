"""웹 대시보드 HTTP 요청 핸들러."""

from __future__ import annotations

import http.cookies
import json
import os
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from websync.i18n import t
from websync.servers.dashboard.session import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SEC,
    session_valid,
    session_value,
    token_matches,
)
from websync.servers.dashboard.templates_loader import dashboard_html, login_html
from websync.servers.http_lifecycle import GracefulHTTPHandler

if TYPE_CHECKING:
    from websync.servers.dashboard.http_server import DashboardHTTPServer


MAX_LOG_LINE_CHARS = 64 * 1024  # 단일 장문 줄 상한 (잘라내고 표시)


def _clip_long_lines(text: str, *, max_chars: int = MAX_LOG_LINE_CHARS) -> str:
    clipped = []
    for line in text.splitlines():
        if len(line) > max_chars:
            line = line[:max_chars] + "…[truncated]"
        clipped.append(line)
    return "\n".join(clipped)


def tail_text(path: str, *, max_lines: int = 100, chunk_size: int = 64 * 1024) -> str:
    """Read at most the last max_lines without loading the whole file.

    The dashboard polls /api/log every few seconds, so a grown daily log must
    not be read in full on every request (ISSUE-004).
    """
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        data = b""
        while size > 0 and data.count(b"\n") <= max_lines:
            step = min(chunk_size, size)
            size -= step
            f.seek(size)
            data = f.read(step) + data
    text = "\n".join(
        data.decode("utf-8", errors="replace").splitlines()[-max_lines:]
    )
    return _clip_long_lines(text)


class DashboardHandler(GracefulHTTPHandler):
    timeout = 2
    protocol_version = "HTTP/1.1"
    MAX_POST_BYTES = 64 * 1024

    def _route(self) -> str:
        """쿼리스트링을 제외한 요청 경로 (OPDS와 대칭)."""
        try:
            return urlsplit(self.path).path or "/"
        except Exception:
            return self.path

    @property
    def _ctx(self) -> "DashboardHTTPServer":
        return self.server  # type: ignore[return-value]

    def log_message(self, format, *args):
        pass

    def _get_cookie(self, name: str) -> str | None:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return None
        jar = http.cookies.SimpleCookie()
        jar.load(raw)
        if name in jar:
            return jar[name].value
        return None

    def _is_authenticated(self) -> bool:
        token = self._ctx.api_token
        if not token:
            return False
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer ") and token_matches(auth[7:].strip(), token):
            return True
        session = self._get_cookie(SESSION_COOKIE_NAME)
        return session_valid(token, session)

    def _require_auth(self) -> bool:
        if self._is_authenticated():
            return True
        self._send_json(401, {"error": "Unauthorized"})
        return False

    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def _send_html(self, html: str):
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def do_GET(self):
        route = self._route()
        if route in ("/", "/login"):
            self._send_html(login_html())
        elif route in ("/dashboard",):
            if not self._require_auth():
                return
            self._send_html(dashboard_html())
        elif route == "/api/log":
            if not self._require_auth():
                return
            log_text = ""
            if self._ctx.get_log_callback:
                log_text = self._ctx.get_log_callback() or ""
            else:
                from websync.core.paths import PROJECT_ROOT

                log_dir = os.path.join(PROJECT_ROOT, "logs")
                if os.path.isdir(log_dir):
                    matching_files = [
                        f
                        for f in os.listdir(log_dir)
                        if f.startswith("sync_") and f.endswith(".log")
                    ]
                    if not matching_files:
                        matching_files = os.listdir(log_dir)
                    if matching_files:
                        matching_files.sort(
                            key=lambda fname: os.path.getmtime(
                                os.path.join(log_dir, fname)
                            ),
                            reverse=True,
                        )
                        try:
                            log_text = tail_text(
                                os.path.join(log_dir, matching_files[0])
                            )
                        except Exception:
                            pass
            self._send_json(200, {"log": log_text})
        elif route == "/api/status":
            if not self._require_auth():
                return
            status = {"running": False, "last_result": {}}
            if self._ctx.pipeline_busy_callback:
                status["running"] = self._ctx.pipeline_busy_callback()
            if self._ctx.get_status_callback:
                status["last_result"] = self._ctx.get_status_callback()
            if self._ctx.get_recent_sync_callback:
                status["recent_sync"] = self._ctx.get_recent_sync_callback()
            self._send_json(200, status)
        else:
            self.send_error(404)

    def do_POST(self):
        # Consume bounded request bodies before responding, including rejected
        # requests. This keeps persistent HTTP framing intact on every route.
        try:
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("Transfer-Encoding is not supported")
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > self.MAX_POST_BYTES:
                raise ValueError("Invalid request body size")
            body_bytes = self.rfile.read(length) if length else b""
            if len(body_bytes) != length:
                raise ValueError("Incomplete request body")
        except (ValueError, OSError) as error:
            self.close_connection = True
            self._send_json(400, {"error": str(error)})
            return
        route = self._route()
        if route == "/api/login":
            token = self._ctx.api_token
            if not token:
                self._send_json(503, {"error": t("dashboard.no_token")})
                return
            auth = self.headers.get("Authorization", "")
            token_ok = auth.startswith("Bearer ") and token_matches(
                auth[7:].strip(), token
            )
            if not token_ok:
                try:
                    body = body_bytes.decode("utf-8") if body_bytes else "{}"
                    data = json.loads(body or "{}")
                    token_ok = token_matches(str(data.get("token") or ""), token)
                except Exception:
                    token_ok = False
            if not token_ok:
                self._send_json(401, {"error": t("dashboard.bad_token")})
                return
            session_val = session_value(token)
            cookie_flags = (
                f"Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_MAX_AGE_SEC}"
            )
            if self._ctx.allow_lan:
                cookie_flags += (
                    "; Secure"
                    if self.headers.get("X-Forwarded-Proto") == "https"
                    else ""
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header(
                "Set-Cookie",
                f"{SESSION_COOKIE_NAME}={session_val}; {cookie_flags}",
            )
            body = b'{"ok": true}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        elif route == "/api/sync":
            if not self._require_auth():
                return
            busy_cb = self._ctx.pipeline_busy_callback
            if busy_cb and busy_cb():
                self._send_json(
                    409, {"ok": False, "message": t("dashboard.already_running")}
                )
                return
            sync_cb = self._ctx.sync_callback
            if not sync_cb:
                self._send_json(
                    503, {"ok": False, "message": t("dashboard.no_sync_cb")}
                )
                return

            # 기동 직전 재확인 (TOCTOU 완화)
            if busy_cb and busy_cb():
                self._send_json(
                    409, {"ok": False, "message": t("dashboard.already_running")}
                )
                return

            # sync_callback 계약:
            # - True / None: 기동 수락 (None 은 하위 호환 — 호출 자체가 수락으로 간주)
            # - False: 락 실패 등으로 거부 → 409
            # 콜백이 동기 블로킹 파이프라인이면 요청 스레드가 오래 점유될 수 있으므로
            # begin_sync_pipeline_async 처럼 "수락 여부만 즉시 반환"하는 형태를 권장한다.
            try:
                result = sync_cb()
            except Exception as e:
                self._send_json(
                    500,
                    {"ok": False, "message": t("dashboard.start_failed", error=e)},
                )
                return

            if result is False:
                self._send_json(
                    409,
                    {
                        "ok": False,
                        "started": False,
                        "message": t("dashboard.cannot_start"),
                    },
                )
                return

            self._send_json(
                202,
                {
                    "ok": True,
                    "started": True,
                    "message": t("dashboard.started"),
                },
            )
        elif route == "/api/cancel":
            if not self._require_auth():
                return
            cancel_cb = self._ctx.cancel_callback
            if not cancel_cb:
                self._send_json(
                    503, {"ok": False, "message": t("dashboard.no_cancel_cb")}
                )
                return
            try:
                cancel_cb()
            except Exception as e:
                self._send_json(
                    500, {"ok": False, "message": t("dashboard.cancel_failed", error=e)}
                )
                return
            self._send_json(
                200, {"ok": True, "message": t("dashboard.cancel_requested")}
            )
        else:
            self.send_error(404)
