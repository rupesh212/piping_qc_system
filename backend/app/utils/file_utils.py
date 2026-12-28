import contextlib
import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import settings

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/tiff"}
ALLOWED_PDF_TYPES = {"application/pdf"}
ALLOWED_EXCEL_TYPES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
}

# Extension → set of allowed content-types
_EXT_TO_CONTENT_TYPES: dict[str, set[str]] = {
    ".jpg": ALLOWED_IMAGE_TYPES,
    ".jpeg": ALLOWED_IMAGE_TYPES,
    ".png": ALLOWED_IMAGE_TYPES,
    ".tif": ALLOWED_IMAGE_TYPES,
    ".tiff": ALLOWED_IMAGE_TYPES,
    ".pdf": ALLOWED_PDF_TYPES,
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    ".xls": {"application/vnd.ms-excel"},
}

# Magic-byte signatures: (offset, bytes)
_MAGIC_SIGNATURES: list[tuple[int, bytes, set[str]]] = [
    (0, b"\xff\xd8\xff", ALLOWED_IMAGE_TYPES),                      # JPEG
    (0, b"\x89PNG\r\n\x1a\n", ALLOWED_IMAGE_TYPES),                 # PNG
    (0, b"II\x2a\x00", ALLOWED_IMAGE_TYPES),                        # TIFF little-endian
    (0, b"MM\x00\x2a", ALLOWED_IMAGE_TYPES),                        # TIFF big-endian
    (0, b"%PDF-", ALLOWED_PDF_TYPES),                               # PDF
    (0, b"PK\x03\x04", {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),  # xlsx (ZIP)
    (0, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", {"application/vnd.ms-excel"}),  # xls (OLE2)
]

_PEEK_SIZE = 16


def _detect_magic(header: bytes) -> set[str]:
    """Return the set of allowed content-types that match the file's magic bytes."""
    for offset, magic, types in _MAGIC_SIGNATURES:
        end = offset + len(magic)
        if len(header) >= end and header[offset:end] == magic:
            return types
    return set()


def sanitize_filename(filename: str | None, max_length: int = 200) -> str:
    """Strip directory components, control chars, and cap length for safe storage/headers."""
    name = Path(filename or "upload").name
    cleaned = "".join(ch if (ch.isalnum() or ch in "._- ") else "_" for ch in name).strip()
    if not cleaned:
        cleaned = "upload"
    if len(cleaned) > max_length:
        stem = Path(cleaned).stem[: max_length - len(Path(cleaned).suffix)]
        cleaned = f"{stem}{Path(cleaned).suffix}"
    return cleaned


def _parse_s3_uri(file_path: str) -> tuple[str, str] | None:
    """Return (bucket, key) for an s3://bucket/key URI, else None."""
    if not file_path.startswith("s3://"):
        return None
    rest = file_path[5:]
    bucket, sep, key = rest.partition("/")
    if not sep or not bucket or not key:
        raise ValueError(f"Malformed S3 URI: {file_path}")
    return bucket, key


def remove_file_safe(file_path: str | None) -> None:
    """Best-effort removal of an uploaded file on local disk or S3."""
    if not file_path:
        return
    try:
        s3_parts = _parse_s3_uri(file_path)
        if s3_parts is not None:
            bucket, key = s3_parts
            from app.services.storage import S3StorageBackend

            S3StorageBackend(bucket=bucket).delete(key)
            return
        path = Path(file_path)
        if path.is_file():
            path.unlink()
    except (OSError, ValueError):
        pass


def stored_file_exists(file_path: str | None) -> bool:
    """Check whether a stored local file or s3:// object exists."""
    if not file_path:
        return False
    s3_parts = _parse_s3_uri(file_path)
    if s3_parts is not None:
        bucket, key = s3_parts
        from app.services.storage import S3StorageBackend

        return S3StorageBackend(bucket=bucket).exists(key)
    return Path(file_path).is_file()


def read_stored_bytes(file_path: str) -> bytes:
    """Read raw bytes from an s3:// URI or a local path inside UPLOAD_DIR."""
    s3_parts = _parse_s3_uri(file_path)
    if s3_parts is not None:
        bucket, key = s3_parts
        from app.services.storage import S3StorageBackend

        return S3StorageBackend(bucket=bucket).read_bytes(key)
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    resolved = Path(file_path).resolve()
    if not resolved.is_relative_to(upload_root) or not resolved.is_file():
        raise FileNotFoundError("Drawing file not available")
    return resolved.read_bytes()


@contextlib.contextmanager
def local_file_context(file_path: str) -> Iterator[str]:
    """
    Yield a local filesystem path for OCR/parsing tools.
    Downloads s3:// objects to a temporary file and removes it on exit.
    """
    s3_parts = _parse_s3_uri(file_path)
    if s3_parts is None:
        yield file_path
        return
    bucket, key = s3_parts
    from app.services.storage import S3StorageBackend

    suffix = Path(key).suffix.lower() or ".bin"
    data = S3StorageBackend(bucket=bucket).read_bytes(key)
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    try:
        tmp.write(data)
        tmp.close()
        yield tmp.name
    finally:
        remove_file_safe(tmp.name)


def save_upload_file(
    upload_file: UploadFile,
    subfolder: str,
    use_storage_backend: bool = False,
) -> str:
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    safe_name = sanitize_filename(upload_file.filename)
    ext = Path(safe_name).suffix.lower()
    unique_name = f"{uuid.uuid4()}{ext}"

    if use_storage_backend and (settings.STORAGE_BACKEND or "local").strip().lower() == "s3":
        from app.services.storage import get_storage_backend

        chunks: list[bytes] = []
        size = 0
        for chunk in iter(lambda: upload_file.file.read(1024 * 1024), b""):
            size += len(chunk)
            if size > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE_MB} MB.",
                )
            chunks.append(chunk)
        storage_key = f"{subfolder.strip('/')}/{unique_name}"
        return get_storage_backend("s3").save_bytes(
            storage_key,
            b"".join(chunks),
            content_type=upload_file.content_type,
        )

    dest_dir = Path(settings.UPLOAD_DIR) / subfolder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / unique_name

    size = 0
    with open(dest_path, "wb") as f:
        for chunk in iter(lambda: upload_file.file.read(1024 * 1024), b""):
            size += len(chunk)
            if size > max_bytes:
                f.close()
                remove_file_safe(str(dest_path))
                raise HTTPException(
                    status_code=413,
                    detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE_MB} MB.",
                )
            f.write(chunk)

    return str(dest_path)


def validate_file_type(upload_file: UploadFile, allowed_types: set[str]) -> None:
    ext = Path(upload_file.filename or "").suffix.lower()
    allowed_for_ext = _EXT_TO_CONTENT_TYPES.get(ext, set())

    header = upload_file.file.read(_PEEK_SIZE)
    upload_file.file.seek(0)
    detected = _detect_magic(header) if header else set()

    # Clients like curl/mobile HTTP libraries often send application/octet-stream.
    # Accept it only when BOTH the extension and magic bytes match an allowed type.
    if upload_file.content_type == "application/octet-stream":
        if allowed_for_ext & allowed_types and detected & allowed_for_ext & allowed_types:
            return
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '{upload_file.content_type}'. Allowed: {allowed_types}",
        )

    # 1. Check client-supplied content-type
    if upload_file.content_type not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '{upload_file.content_type}'. Allowed: {allowed_types}",
        )

    # 2. Validate file extension is consistent with content-type
    if allowed_for_ext and upload_file.content_type not in allowed_for_ext:
        raise HTTPException(
            status_code=415,
            detail=(
                f"File extension '{ext}' is inconsistent with "
                f"content type '{upload_file.content_type}'."
            ),
        )

    # 3. Inspect magic bytes
    if detected and upload_file.content_type not in detected:
        raise HTTPException(
            status_code=415,
            detail=(
                f"File content does not match declared type "
                f"'{upload_file.content_type}'."
            ),
        )
