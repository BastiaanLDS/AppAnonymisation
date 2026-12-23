from io import BytesIO

import pytest
from PIL import Image

from app.services.avatar_image import normalize_avatar


def make_image(image_format: str = "PNG", size: tuple[int, int] = (32, 32)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, "orange").save(buffer, format=image_format)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("image_format", "expected_type", "extension"),
    [
        ("PNG", "image/png", "png"),
        ("JPEG", "image/jpeg", "jpg"),
        ("WEBP", "image/webp", "webp"),
    ],
)
def test_normalize_avatar_accepts_supported_image_formats(image_format, expected_type, extension):
    content, content_type, actual_extension = normalize_avatar(make_image(image_format))

    assert content
    assert content_type == expected_type
    assert actual_extension == extension
    with Image.open(BytesIO(content)) as image:
        assert image.format == image_format


def test_normalize_avatar_rejects_non_image_content():
    with pytest.raises(ValueError, match="image valide"):
        normalize_avatar(b"not an image")


def test_normalize_avatar_rejects_oversized_content():
    with pytest.raises(ValueError, match="5 Mo"):
        normalize_avatar(b"x" * (5 * 1024 * 1024 + 1))


def test_normalize_avatar_rejects_excessive_dimensions():
    with pytest.raises(ValueError, match="4096"):
        normalize_avatar(make_image(size=(4097, 1)))
