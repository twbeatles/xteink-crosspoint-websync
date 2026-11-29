"""HTTP response framing and bounded graceful connection shutdown."""

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler


class GracefulHTTPHandler(BaseHTTPRequestHandler):
    def finish(self):
        try:
            super().finish()
        finally:
            if getattr(self, "close_connection", True):
                # Half-close writes first, then drain a bounded amount of input.
                # Closing a socket with unread data can reset an already-sent
                # response. Never drain indefinitely on malformed requests.
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                    self.connection.settimeout(0.1)
                    deadline = time.monotonic() + 0.2
                    remaining = 64 * 1024
                    while remaining > 0 and time.monotonic() < deadline:
                        chunk = self.connection.recv(min(8192, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                except OSError:
                    pass


class InflightTrackingMixin:
    """진행 중 요청 수 추적 — stop() 시점의 잔여 요청을 로그에 남기기 위한 최소 계측.

    동작 변경 없음: 카운터 증감만 하며 요청 처리를 가로채지 않는다.
    """

    def _init_inflight_tracking(self) -> None:
        self._inflight_count = 0
        self._inflight_lock = threading.Lock()

    @property
    def pending_requests(self) -> int:
        return int(getattr(self, "_inflight_count", 0))

    def process_request(self, request, client_address):  # noqa: D102
        lock = getattr(self, "_inflight_lock", None)
        if lock is None:
            return super().process_request(request, client_address)
        with lock:
            self._inflight_count += 1
        try:
            super().process_request(request, client_address)
        finally:
            with lock:
                self._inflight_count -= 1


class ExclusiveBindMixin:
    # Microsoft recommends exclusive binding on Windows; SO_REUSEADDR there
    # permits competing bindings with indeterminate behavior:
    # https://learn.microsoft.com/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()
