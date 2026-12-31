"""DNS-rebinding-proof SSRF-safe resource link validation and availability checker.

Security invariants (Safeguard #3):
- Resolves DNS once per hop and validates EVERY resolved IP address (IPv4 & IPv6,
  including IPv4-mapped IPv6 like `::ffff:127.0.0.1`).
- Blocks private, loopback, link-local, multicast, unspecified, reserved, and cloud
  metadata addresses (`169.254.169.254`, `fd00:ec2::254`).
- Pins the actual outbound TCP socket connection to the validated numeric IP while
  preserving TLS SNI (`server_hostname`) and the original `Host` header — eliminating
  DNS rebinding / TOCTOU bypasses!
- Validates every redirect hop manually (`follow_redirects=False`, max 5 hops).

Honesty invariants (Safeguard #4):
- NEVER overwrites or deletes `resources.url` (original URL always preserved).
- Logs redirect targets strictly in `link_check_logs.final_url`.
- Classifies `401/403/429/timeout/DNS flake` as `unverified` (never falsely `unavailable`).
- Uses official YouTube Data API v3 batch status checks for YouTube videos/playlists.
"""

import ipaddress
import socket
import ssl
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import httpcore
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import (
    extract_youtube_playlist_id,
    extract_youtube_video_id,
    validate_safe_external_url,
)
from app.integrations import youtube_client
from app.models.ops import LinkCheckLog
from app.models.resource import Resource

_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "metadata.goog",
        "metadata.azure.internal",
        "instance-data",
    }
)
_BLOCKED_METADATA_IPS = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("fd00:ec2::254"),
    }
)
_MAX_REDIRECTS = 5
_HTTP_TIMEOUT_SECONDS = 8.0


def is_ip_allowed(raw_ip: str) -> bool:
    """Return True iff the IP address is strictly global/public unicast."""
    try:
        ip = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False

    # Unwrap IPv4-mapped IPv6 (e.g., ::ffff:127.0.0.1 -> 127.0.0.1)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if ip in _BLOCKED_METADATA_IPS:
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    return ip.is_global


def resolve_and_validate_host(host: str, port: int) -> list[str]:
    """Resolve DNS once and verify EVERY returned address is globally routable."""
    normalized = host.lower().strip().rstrip(".")
    if not normalized or normalized in _BLOCKED_METADATA_HOSTS:
        raise AppError(
            code="UNSAFE_URL",
            message="Host is blocked by SSRF policy.",
            status_code=400,
        )

    # Reject literal IP bypasses immediately
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        pass
    else:
        if not is_ip_allowed(normalized):
            raise AppError(
                code="UNSAFE_URL",
                message="Private, loopback, reserved, or metadata IP is blocked.",
                status_code=400,
            )
        return [normalized]

    try:
        infos = socket.getaddrinfo(normalized, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise AppError(
            code="DNS_RESOLUTION_FAILED",
            message="Could not resolve target hostname.",
            status_code=502,
        ) from exc

    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_str = str(sockaddr[0])
        if not is_ip_allowed(ip_str):
            raise AppError(
                code="UNSAFE_URL",
                message="Target hostname resolved to a disallowed IP address.",
                status_code=400,
            )
        if ip_str not in ips:
            ips.append(ip_str)

    if not ips:
        raise AppError(
            code="DNS_RESOLUTION_FAILED",
            message="Hostname resolved to zero IP addresses.",
            status_code=502,
        )
    return ips


class _PinnedConnectionBackend(httpcore.SyncBackend):
    """Connects strictly to pre-validated numeric IP, preventing DNS rebinding."""

    def __init__(self, pinned_ip: str) -> None:
        super().__init__()
        self.pinned_ip = pinned_ip

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        # Ignore hostname re-resolution; always dial the already-validated numeric IP!
        return super().connect_tcp(
            self.pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


def _pinned_request_once(
    *,
    method: str,
    url: str,
    pinned_ip: str,
    timeout: float = _HTTP_TIMEOUT_SECONDS,
) -> httpx.Response:
    """Issue a single HTTP(S) request pinned to `pinned_ip` with TLS SNI & Host intact."""
    parsed = urlparse(url)
    is_https = parsed.scheme.lower() == "https"
    host = parsed.hostname or ""
    port = parsed.port or (443 if is_https else 80)
    host_header = f"{host}:{parsed.port}" if parsed.port else host

    backend = _PinnedConnectionBackend(pinned_ip=pinned_ip)
    ssl_context = ssl.create_default_context() if is_https else None
    pool = httpcore.ConnectionPool(
        ssl_context=ssl_context,
        network_backend=backend,
        retries=0,
    )
    try:
        headers = [
            (b"Host", host_header.encode("ascii")),
            (b"User-Agent", b"SyllabusSync-LinkChecker/1.0"),
            (b"Accept", b"*/*"),
        ]
        if method == "GET":
            headers.append((b"Range", b"bytes=0-0"))
        path = parsed.path or "/"
        target = f"{path}?{parsed.query}" if parsed.query else path
        core_url = httpcore.URL(
            scheme=parsed.scheme.encode("ascii"),
            host=host.encode("ascii"),
            port=port,
            target=target.encode("ascii"),
        )
        with pool.stream(
            method=method,
            url=core_url,
            headers=headers,
            extensions={
                "timeout": {
                    "connect": timeout,
                    "read": timeout,
                    "write": timeout,
                    "pool": timeout,
                }
            },
        ) as resp:
            return httpx.Response(
                status_code=resp.status,
                headers=[(k.decode("latin-1"), v.decode("latin-1")) for k, v in resp.headers],
                request=httpx.Request(method, url),
            )
    finally:
        pool.close()


def check_http_url_safe(raw_url: str) -> dict[str, Any]:
    """Validate an external HTTP(S) URL with DNS pinning and per-hop redirect validation."""
    current_url = raw_url.strip()
    hops = 0

    while True:
        try:
            validate_safe_external_url(current_url, allow_book_piracy_check=False)
        except AppError as exc:
            return {
                "availability_status": "unverified",
                "availability_reason": f"blocked_unsafe_url:{exc.code}",
                "http_status": None,
                "final_url": None,
                "error_reason": exc.message,
            }

        parsed = urlparse(current_url)
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            pinned_ips = resolve_and_validate_host(parsed.hostname or "", port)
        except AppError as exc:
            return {
                "availability_status": "unverified",
                "availability_reason": exc.code.lower(),
                "http_status": None,
                "final_url": current_url,
                "error_reason": exc.message,
            }

        try:
            resp = _pinned_request_once(
                method="HEAD", url=current_url, pinned_ip=pinned_ips[0]
            )
            if resp.status_code in {405, 501}:
                resp = _pinned_request_once(
                    method="GET", url=current_url, pinned_ip=pinned_ips[0]
                )
        except (httpcore.TimeoutException, httpx.TimeoutException):
            return {
                "availability_status": "unverified",
                "availability_reason": "timeout",
                "http_status": None,
                "final_url": current_url,
                "error_reason": "Request timed out.",
            }
        except (httpcore.NetworkError, httpx.HTTPError, OSError, ssl.SSLError) as exc:
            return {
                "availability_status": "unverified",
                "availability_reason": f"network_error:{type(exc).__name__}",
                "http_status": None,
                "final_url": current_url,
                "error_reason": f"Network or TLS check failed ({type(exc).__name__}).",
            }

        if resp.status_code in {301, 302, 303, 307, 308}:
            location = resp.headers.get("location")
            if not location:
                return {
                    "availability_status": "unverified",
                    "availability_reason": "redirect_without_location",
                    "http_status": resp.status_code,
                    "final_url": current_url,
                    "error_reason": "Redirect response omitted Location header.",
                }
            hops += 1
            if hops > _MAX_REDIRECTS:
                return {
                    "availability_status": "unverified",
                    "availability_reason": "too_many_redirects",
                    "http_status": resp.status_code,
                    "final_url": current_url,
                    "error_reason": f"Exceeded {_MAX_REDIRECTS} redirect hops.",
                }
            current_url = urljoin(current_url, location)
            continue

        code = resp.status_code
        if 200 <= code < 300:
            return {
                "availability_status": "available",
                "availability_reason": None,
                "http_status": code,
                "final_url": current_url,
                "error_reason": None,
            }
        if code in {404, 410}:
            return {
                "availability_status": "unavailable",
                "availability_reason": f"http_{code}",
                "http_status": code,
                "final_url": current_url,
                "error_reason": f"Resource returned HTTP {code}.",
            }
        # 401/403 (bot protection/WAF), 429 (rate limit), 5xx -> honest unverified
        return {
            "availability_status": "unverified",
            "availability_reason": f"http_{code}",
            "http_status": code,
            "final_url": current_url,
            "error_reason": f"Server returned HTTP {code}; availability unverified.",
        }


def _record_check(db: Session, *, resource: Resource, result: dict[str, Any]) -> None:
    now = datetime.now(UTC)
    # Preserve original resource.url untouched!
    resource.last_checked_at = now
    resource.last_http_status = result.get("http_status")
    resource.availability_status = result["availability_status"]
    resource.availability_reason = result.get("availability_reason")
    db.add(
        LinkCheckLog(
            resource_id=resource.id,
            http_status=result.get("http_status"),
            final_url=result.get("final_url"),
            error_reason=result.get("error_reason"),
            checked_at=now,
        )
    )


def check_resources_batch(
    db: Session,
    *,
    resource_ids: list[uuid.UUID],
) -> dict[str, int]:
    """Check availability for a batch of resources (YouTube via API, others via pinned HTTP)."""
    unique_ids = list(dict.fromkeys(resource_ids))
    if not unique_ids:
        return {"checked": 0, "available": 0, "unavailable": 0, "unverified": 0}

    rows = list(db.execute(select(Resource).where(Resource.id.in_(unique_ids))).scalars().all())
    yt_videos: list[tuple[Resource, str]] = []
    yt_playlists: list[tuple[Resource, str]] = []
    other_resources: list[Resource] = []

    for res in rows:
        if res.external_provider == "youtube":
            if res.resource_type == "youtube_playlist":
                pid = res.external_id or extract_youtube_playlist_id(res.url)
                if pid:
                    yt_playlists.append((res, pid))
                    continue
            else:
                vid = res.external_id or extract_youtube_video_id(res.url)
                if vid:
                    yt_videos.append((res, vid))
                    continue
        other_resources.append(res)

    counts = {"checked": 0, "available": 0, "unavailable": 0, "unverified": 0}

    # YouTube videos via official Data API v3 (1 read unit per 50 videos)
    if yt_videos:
        try:
            statuses = youtube_client.fetch_videos_status(
                db, video_ids=[vid for _, vid in yt_videos]
            )
            for res, vid in yt_videos:
                st = statuses.get(vid)
                if st is None:
                    result = {
                        "availability_status": "unavailable",
                        "availability_reason": "youtube_missing_or_deleted",
                        "http_status": 404,
                        "final_url": res.url,
                        "error_reason": (
                            "Video not returned by YouTube Data API (deleted or private)."
                        ),
                    }
                else:
                    privacy = str(st.get("privacyStatus") or "").lower()
                    if privacy == "public":
                        result = {
                            "availability_status": "available",
                            "availability_reason": None,
                            "http_status": 200,
                            "final_url": res.url,
                            "error_reason": None,
                        }
                    else:
                        result = {
                            "availability_status": "unavailable",
                            "availability_reason": f"youtube_{privacy or 'restricted'}",
                            "http_status": 403,
                            "final_url": res.url,
                            "error_reason": f"YouTube privacyStatus is '{privacy}'.",
                        }
                _record_check(db, resource=res, result=result)
                counts["checked"] += 1
                counts[result["availability_status"]] += 1
        except AppError as exc:
            for res, _vid in yt_videos:
                result = {
                    "availability_status": "unverified",
                    "availability_reason": exc.code.lower(),
                    "http_status": None,
                    "final_url": res.url,
                    "error_reason": exc.message,
                }
                _record_check(db, resource=res, result=result)
                counts["checked"] += 1
                counts["unverified"] += 1

    # YouTube playlists via official Data API v3 (1 read unit per 50 playlists)
    if yt_playlists:
        try:
            statuses = youtube_client.fetch_playlists_status(
                db, playlist_ids=[pid for _, pid in yt_playlists]
            )
            for res, pid in yt_playlists:
                st = statuses.get(pid)
                if st is None:
                    result = {
                        "availability_status": "unavailable",
                        "availability_reason": "youtube_missing_or_deleted",
                        "http_status": 404,
                        "final_url": res.url,
                        "error_reason": "Playlist not returned by YouTube Data API.",
                    }
                else:
                    privacy = str(st.get("privacyStatus") or "").lower()
                    if privacy == "public":
                        result = {
                            "availability_status": "available",
                            "availability_reason": None,
                            "http_status": 200,
                            "final_url": res.url,
                            "error_reason": None,
                        }
                    else:
                        result = {
                            "availability_status": "unavailable",
                            "availability_reason": f"youtube_{privacy or 'restricted'}",
                            "http_status": 403,
                            "final_url": res.url,
                            "error_reason": f"YouTube playlist privacyStatus is '{privacy}'.",
                        }
                _record_check(db, resource=res, result=result)
                counts["checked"] += 1
                counts[result["availability_status"]] += 1
        except AppError as exc:
            for res, _pid in yt_playlists:
                result = {
                    "availability_status": "unverified",
                    "availability_reason": exc.code.lower(),
                    "http_status": None,
                    "final_url": res.url,
                    "error_reason": exc.message,
                }
                _record_check(db, resource=res, result=result)
                counts["checked"] += 1
                counts["unverified"] += 1

    # Non-YouTube links via DNS-pinned SSRF-safe HTTP check
    for res in other_resources:
        result = check_http_url_safe(res.url)
        _record_check(db, resource=res, result=result)
        counts["checked"] += 1
        counts[result["availability_status"]] += 1

    db.commit()
    return counts
