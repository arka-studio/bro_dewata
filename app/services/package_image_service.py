from __future__ import annotations

from typing import Any, Sequence

from fastapi import UploadFile

from app.core.config import settings
from app.services.r2_storage_service import R2StorageError, upload_file_to_r2


def _has_real_upload(file: UploadFile | None) -> bool:
    return bool(file and file.filename and str(file.filename).strip())


def package_image_path_prefix() -> str:
    return str(getattr(settings, "R2_PACKAGE_IMAGE_PATH_PREFIX", "") or "packages").strip().strip("/")


async def upload_package_image(
    file: UploadFile | None,
    *,
    package_slug: str,
    image_type: str = "gallery",
) -> dict[str, Any] | None:
    if not _has_real_upload(file):
        return None

    result = await upload_file_to_r2(
        file,  # type: ignore[arg-type]
        prefix=package_image_path_prefix(),
        owner_slug=package_slug,
        image_type=image_type,
    )
    return result.to_dict()


async def upload_package_images(
    files: Sequence[UploadFile] | None,
    *,
    package_slug: str,
    image_type: str = "gallery",
    max_files: int = 5,
) -> list[dict[str, Any]]:
    real_files = [file for file in files or [] if _has_real_upload(file)]
    if not real_files:
        return []
    if len(real_files) > max_files:
        raise R2StorageError(f"Too many package images uploaded: {len(real_files)} > {max_files}")

    uploaded: list[dict[str, Any]] = []
    for index, file in enumerate(real_files, start=1):
        result = await upload_package_image(
            file,
            package_slug=package_slug,
            image_type=f"{image_type}-{index}",
        )
        if result:
            uploaded.append(result)
    return uploaded
