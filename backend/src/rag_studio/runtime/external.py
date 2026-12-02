"""외부 RAG HTTPS 전송. 정확한 allowlist와 DNS 결과 검사 후 공개 IP에 연결하고 원래 호스트로 TLS 검증."""

from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import ssl
import time
from typing import Any
from urllib.parse import urlsplit

from ..errors import DomainError

MAX_BYTES = 64 * 1024


def _error(code: str, message: str) -> DomainError:
    return DomainError(code, message, status_code=422)


def endpoint(url: str, hosts: list[str]) -> tuple[str, str]:
    try:
        p = urlsplit(url)
        host = p.hostname
        port = p.port
    except ValueError as exc:
        raise _error("EXTERNAL_URL", "올바른 HTTPS 주소를 입력하세요") from exc
    if (
        p.scheme != "https"
        or not host
        or host not in hosts
        or port not in (None, 443)
        or p.username is not None
        or p.password is not None
        or p.fragment
        or p.query
        or p.path.startswith("//")
        or any(ord(c) < 32 for c in url)
    ):
        raise _error("EXTERNAL_URL", "허용된 HTTPS 호스트의 경로만 사용할 수 있어요(443, 쿼리·인증정보 제외)")
    return host, p.path or "/"


def resolve_public(host: str) -> str:
    try:
        addresses = sorted({str(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    except OSError as exc:
        raise _error("EXTERNAL_DNS", "외부 호스트 DNS를 확인할 수 없어요") from exc
    if not addresses:
        raise _error("EXTERNAL_DNS", "호스트에 연결할 주소가 없어요")
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or isinstance(ip, ipaddress.IPv6Address)
            and (ip.ipv4_mapped is not None or ip.scope_id is not None)
        ):
            raise _error("SSRF_BLOCKED", "사설·로컬·예약 주소가 포함되어 연결을 차단했어요")
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    """검사한 IP로만 TCP 연결. TLS SNI 및 인증서는 원래 allowlist hostname으로 확인."""

    def __init__(self, host: str, ip: str, timeout: float):
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self.ip = ip
        self.connect_timeout = timeout

    def connect(self) -> None:
        raw = socket.create_connection((self.ip, 443), timeout=self.connect_timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def request_json(
    url: str, hosts: list[str], question_field: str, question: str, key: str | None, timeout: float
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    host, path = endpoint(url, hosts)
    ip = resolve_public(host)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _error("EXTERNAL_TIMEOUT", "DNS 확인 중 시간 제한을 넘었어요")
    headers = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Encoding": "identity"}
    if key:
        headers["Authorization"] = "Bearer " + key
    conn = PinnedHTTPS(host, ip, remaining)
    try:
        conn.request(
            "POST", path, body=json.dumps({question_field: question}, ensure_ascii=False).encode(), headers=headers
        )
        response = conn.getresponse()
        if 300 <= response.status < 400:
            raise _error("SSRF_REDIRECT", "리디렉션은 따라가지 않아요")
        if response.status in (401, 403):
            raise _error("EXTERNAL_AUTH", "인증이 거부됐어요 — 환경 변수의 키를 확인하세요")
        if not 200 <= response.status < 300:
            raise _error("EXTERNAL_HTTP", f"외부 서버 응답 오류({response.status})")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise _error("EXTERNAL_ENCODING", "압축 응답은 지원하지 않아요")
        data = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _error("EXTERNAL_TIMEOUT", "응답 시간 제한을 넘었어요")
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            part = response.read1(min(8192, MAX_BYTES + 1 - len(data)))
            if not part:
                break
            data.extend(part)
            if len(data) > MAX_BYTES:
                raise _error("EXTERNAL_SIZE", "응답이 64KB를 넘었어요")
        if time.monotonic() > deadline:
            raise _error("EXTERNAL_TIMEOUT", "응답 시간 제한을 넘었어요")
        try:
            result = json.loads(data)
        except (ValueError, UnicodeError) as exc:
            raise _error("EXTERNAL_JSON", "JSON 객체 응답이 필요해요") from exc
        if not isinstance(result, dict):
            raise _error("EXTERNAL_JSON", "JSON 객체 응답이 필요해요")
        return result
    except TimeoutError as exc:
        raise _error("EXTERNAL_TIMEOUT", "외부 응답 시간 제한을 넘었어요") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise _error("EXTERNAL_CONNECT", "외부 서버 연결 또는 TLS 검증에 실패했어요") from exc
    finally:
        conn.close()
