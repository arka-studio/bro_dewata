"""
Global Image Engine Utility.

Responsibilities
----------------
1. Accept an uploaded file object (UploadFile or raw bytes).
2. Optionally resize to a max-edge dimension (configurable).
3. Convert to WebP at a configurable quality level.
4. Save using a slug-based naming convention:
       static/uploads/<slug>-<uuid_fragment>.webp
5. Return the relative URL path for storage in MongoDB.

Usage
-----
    from app.services.image_engine import ImageEngine

    engine = ImageEngine()
    url = await engine.process(file=upload_file, slug="bro-dewata-tour")
    # → "static/uploads/bro-dewata-tour-a1b2c3d4.webp"
"""

import io
import logging
import re
import uuid
from pathlib import Path

from fastapi import UploadFile
from PIL import Image

from app.core.config import settings

logger = logging.getLogger(__name__)


def _slugify(text: str) -> str:
    """Convert arbitrary text to a URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    text = re.sub(r"^-+|-+$", "", text)
    return text or "image"


class ImageEngine:
    """
    Singleton-friendly image processing service.
    Instantiate once (e.g. as a module-level object) and reuse.
    """

    def __init__(
        self,
        upload_dir: str | None = None,
        quality: int | None = None,
        max_dimension: int | None = None,
    ) -> None:
        self.upload_dir = Path(upload_dir or settings.UPLOAD_DIR)
        self.quality = quality or settings.WEBP_QUALITY
        self.max_dimension = max_dimension or settings.MAX_IMAGE_DIMENSION
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def process(
        self,
        file: UploadFile,
        slug: str = "image",
    ) -> str:
        """
        Read, resize, convert to WebP and persist an uploaded image.

        Parameters
        ----------
        file : UploadFile
            The incoming multipart file from FastAPI.
        slug : str
            Human-readable base name (will be slugified).

        Returns
        -------
        str
            Relative path suitable for storage and serving via /static.
            e.g. "static/uploads/bali-tour-a1b2c3d4.webp"
        """
        raw_bytes = await file.read()
        return await self._process_bytes(raw_bytes, slug)

    async def process_bytes(self, data: bytes, slug: str = "image") -> str:
        """Same as `process` but accepts raw bytes directly."""
        return await self._process_bytes(data, slug)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _process_bytes(self, data: bytes, slug: str) -> str:
        safe_slug = _slugify(slug)
        uid = uuid.uuid4().hex[:8]
        filename = f"{safe_slug}-{uid}.webp"
        dest_path = self.upload_dir / filename

        img = self._open_image(data)
        img = self._resize(img)
        self._save_webp(img, dest_path)

        relative_url = f"static/uploads/{filename}"
        logger.info("Image saved → %s", relative_url)
        return relative_url

    def _open_image(self, data: bytes) -> Image.Image:
        try:
            img = Image.open(io.BytesIO(data))
            # Ensure we have an RGB image (strips alpha / palette modes safely)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            return img
        except Exception as exc:
            raise ValueError(f"Cannot open image: {exc}") from exc

    def _resize(self, img: Image.Image) -> Image.Image:
        """Downscale if longest edge exceeds MAX_IMAGE_DIMENSION."""
        w, h = img.size
        longest = max(w, h)
        if longest <= self.max_dimension:
            return img
        scale = self.max_dimension / longest
        new_size = (int(w * scale), int(h * scale))
        return img.resize(new_size, Image.LANCZOS)

    def _save_webp(self, img: Image.Image, path: Path) -> None:
        """Persist image as WebP, preserving transparency when present."""
        save_kwargs: dict = {"format": "WEBP", "quality": self.quality}
        if img.mode == "RGBA":
            save_kwargs["lossless"] = False
        img.save(path, **save_kwargs)


# Module-level singleton – import and use directly.
image_engine = ImageEngine()
