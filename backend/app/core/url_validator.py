"""URL validation, canonicalization, SSRF guards, and piracy-domain blocking."""

import ipaddress
import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from app.core.exceptions import AppError

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "si",
    "feature",
    "pp",
    "fbclid",
    "gclid",
}

# Known unauthorized copyrighted-book piracy hosts blocked for legal compliance.
_BLOCKED_PIRACY_DOMAINS = (
    "libgen.is",
    "libgen.rs",
    "libgen.li",
    "libgen.st",
    "z-lib.org",
    "z-lib.io",
    "z-library.sk",
    "b-ok.cc",
    "pdfdrive.com",
    "sci-hub.se",
    "sci-hub.st",
    "annas-archive.org",
)

_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def validate_safe_external_url(raw_url: str, *, allow_book_piracy_check: bool = True) -> str:
    """Ensure URL is http/https, has valid public host, and is not a blocked piracy domain."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise AppError(
            code="INVALID_URL",
            message="URL must use http:// or https:// and include a valid host.",
            status_code=400,
        )

    host = (parsed.hostname or "").lower().strip(".")
    if host in {"localhost", "metadata.google.internal"}:
        raise AppError(
            code="UNSAFE_URL",
            message="Private or local URLs are not allowed.",
            status_code=400,
        )

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise AppError(
                code="UNSAFE_URL",
                message="Private or loopback IP URLs are not allowed.",
                status_code=400,
            )
    except ValueError:
        pass  # hostname, not IP literal

    if allow_book_piracy_check and any(
        host == blocked or host.endswith(f".{blocked}") for blocked in _BLOCKED_PIRACY_DOMAINS
    ):
        raise AppError(
            code="PIRACY_LINK_BLOCKED",
            message=(
                "Unauthorized book download links are prohibited. "
                "Use official purchase, library, or preview links only."
            ),
            status_code=400,
        )

    return url


def extract_youtube_video_id(url: str) -> str | None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in {"youtu.be", "www.youtu.be"}:
        vid = parsed.path.strip("/").split("/")[0]
        return vid if _YOUTUBE_ID_RE.match(vid) else None
    if "youtube.com" in host:
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [""])[0]
            return vid if _YOUTUBE_ID_RE.match(vid) else None
        for prefix in ("/embed/", "/shorts/", "/live/"):
            if parsed.path.startswith(prefix):
                vid = parsed.path[len(prefix) :].split("/")[0]
                return vid if _YOUTUBE_ID_RE.match(vid) else None
    return None


def extract_youtube_playlist_id(url: str) -> str | None:
    parsed = urlparse(url)
    if "youtube.com" not in (parsed.hostname or "").lower():
        return None
    plist = parse_qs(parsed.query).get("list", [""])[0]
    return plist if _YOUTUBE_ID_RE.match(plist) else None


def canonicalize_url(raw_url: str) -> str:
    """Normalize URL for reliable deduplication across tracking params and YouTube aliases."""
    safe = validate_safe_external_url(raw_url)
    parsed = urlparse(safe)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    # Canonical YouTube URLs
    yt_vid = extract_youtube_video_id(safe)
    if yt_vid and "list=" not in parsed.query:
        return f"https://www.youtube.com/watch?v={yt_vid}"
    yt_plist = extract_youtube_playlist_id(safe)
    if yt_plist and parsed.path.startswith("/playlist"):
        return f"https://www.youtube.com/playlist?list={yt_plist}"

    query_pairs = parse_qs(parsed.query, keep_blank_values=False)
    cleaned_q = {
        k: v for k, v in sorted(query_pairs.items()) if k.lower() not in _TRACKING_PARAMS
    }
    path = parsed.path.rstrip("/") or "/"
    scheme = "https" if parsed.scheme.lower() == "https" else "http"
    return urlunparse((scheme, host, path, "", urlencode(cleaned_q, doseq=True), ""))
