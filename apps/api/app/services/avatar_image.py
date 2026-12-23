from io import BytesIO

from PIL import Image, UnidentifiedImageError


MAX_AVATAR_BYTES = 5 * 1024 * 1024
MAX_AVATAR_DIMENSION = 4096
MAX_AVATAR_PIXELS = 16_000_000

_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


def normalize_avatar(content: bytes) -> tuple[bytes, str, str]:
    """Validate and re-encode an avatar, stripping metadata and limiting dimensions."""
    if not content or len(content) > MAX_AVATAR_BYTES:
        raise ValueError("La photo doit peser entre 1 octet et 5 Mo")
    try:
        with Image.open(BytesIO(content)) as source:
            image_format = source.format
            if image_format not in _FORMATS:
                raise ValueError("Format accepté : JPEG, PNG ou WebP")
            source.verify()

        with Image.open(BytesIO(content)) as source:
            if source.width > MAX_AVATAR_DIMENSION or source.height > MAX_AVATAR_DIMENSION:
                raise ValueError("La photo ne doit pas dépasser 4096 pixels de côté")
            if source.width * source.height > MAX_AVATAR_PIXELS:
                raise ValueError("La résolution de la photo est trop élevée")
            source.load()
            if image_format == "JPEG":
                image = source.convert("RGB")
            elif image_format == "PNG":
                image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
            else:
                image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
            output = BytesIO()
            save_format = "PNG" if image_format == "PNG" else image_format
            image.save(output, format=save_format, optimize=True)
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("Le fichier sélectionné n'est pas une image valide") from None

    content_type, extension = _FORMATS[image_format]
    return output.getvalue(), content_type, extension
