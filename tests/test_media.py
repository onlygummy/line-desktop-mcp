"""Image format checks: magic-byte detection and MIME names."""

from __future__ import annotations

from line_desktop_mcp import media

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 8
GIF = b"GIF89a" + b"\x00" * 8
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 8


def test_image_ext_recognises_the_formats_a_bubble_can_carry() -> None:
    assert media.image_ext(JPEG) == "jpg"
    assert media.image_ext(PNG) == "png"
    assert media.image_ext(GIF) == "gif"
    assert media.image_ext(WEBP) == "webp"


def test_image_ext_rejects_everything_else() -> None:
    assert media.image_ext(b"%PDF-1.7") is None
    assert media.image_ext(b"") is None


def test_mime_type_names_each_supported_extension() -> None:
    assert media.mime_type("jpg") == "image/jpeg"
    assert media.mime_type("png") == "image/png"
    assert media.mime_type("gif") == "image/gif"
    assert media.mime_type("webp") == "image/webp"
    assert media.mime_type("bin") == "application/octet-stream"
