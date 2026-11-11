import hashlib
import os
import uuid
from pathlib import Path

import aiofiles
from fastapi import UploadFile, HTTPException

from app.database.database import BACKEND_DIR

STORAGE_DIR = os.getenv("STORAGE_DIR", str(BACKEND_DIR / "storage"))
os.makedirs(STORAGE_DIR, exist_ok=True)

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB

# Stored extension comes from the declared type, never from the client filename.
# shortcut: the type is client-declared; byte-level sniffing (python-magic) is a later hardening step.
MIME_TO_EXTENSION = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "video/mp4": "mp4",
    "audio/mpeg": "mp3",
}


async def save_upload_and_hash(file: UploadFile) -> tuple[str, str, str]:
    """Saves the uploaded file to disk and returns (media_id, file_path, file_hash).

    On any failure the partial file is removed before the error propagates.
    """
    extension = MIME_TO_EXTENSION.get(file.content_type or "")
    if extension is None:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type. Allowed types are: {', '.join(MIME_TO_EXTENSION)}",
        )

    media_id = str(uuid.uuid4())
    file_path = os.path.join(STORAGE_DIR, f"{media_id}.{extension}")

    # Hash incrementally while streaming to disk to avoid loading the file in memory
    sha256_hash = hashlib.sha256()
    total_size = 0
    chunk_size = 1024 * 1024  # 1 MB chunks

    try:
        async with aiofiles.open(file_path, "wb") as out_file:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break

                total_size += len(chunk)
                if total_size > MAX_FILE_SIZE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File content exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
                    )

                sha256_hash.update(chunk)
                await out_file.write(chunk)
    except BaseException:
        remove_file_quietly(file_path)
        raise

    return media_id, file_path, sha256_hash.hexdigest()


def remove_file_quietly(path: str) -> None:
    """Delete a stored file; ignore a missing file."""
    Path(path).unlink(missing_ok=True)
