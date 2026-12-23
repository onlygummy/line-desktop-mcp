"""Image format checks: identify what a LINE image bubble carries.

Pure functions so the magic-byte cases are testable without network or disk.
Images stay in memory and are never written to disk.
"""

from __future__ import annotations

# Magic-byte prefixes for the formats a LINE image bubble can carry. Order
# matters only for readability; the values are distinct.
_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)

#: MIME type for each extension `image_ext` can return.
_MIME: dict[str, str] = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}


def image_ext(data: bytes) -> str | None:
    """File extension when the bytes are an image we can hand to a model."""
    if not data:
        return None
    for prefix, ext in _MAGIC:
        if data.startswith(prefix):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def mime_type(ext: str) -> str:
    """MIME type for an extension from `image_ext`."""
    return _MIME.get(ext, "application/octet-stream")
