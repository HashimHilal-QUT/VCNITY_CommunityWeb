"""Persistent local filesystem adapter for the API's Azure Blob operations."""

from pathlib import Path
from typing import Any
from urllib.parse import quote

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError


def _safe_path(root: Path, container: str, blob: str) -> Path:
    for name in (container, blob):
        if name in ("", ".", "..") or "/" in name or "\\" in name:
            raise ValueError("Invalid media path.")
    root = root.resolve()
    path = (root / container / blob).resolve()
    try:
        path.relative_to(root)
    except ValueError as error:
        raise ValueError("Invalid media path.") from error
    return path


class LocalBlobDownload:
    def __init__(self, path: Path):
        self.path = path

    def readall(self) -> bytes:
        try:
            return self.path.read_bytes()
        except FileNotFoundError as error:
            raise ResourceNotFoundError("Image not found.") from error


class LocalBlobClient:
    def __init__(self, root: Path, container: str, blob: str):
        self.path = _safe_path(root, container, blob)
        self.container = container
        self.blob = blob

    @property
    def url(self) -> str:
        return f"/api/media/{quote(self.container, safe='')}/{quote(self.blob, safe='')}"

    def upload_blob(self, data: bytes, overwrite: bool = False, content_settings: Any = None) -> None:
        _ = content_settings
        if self.path.exists() and not overwrite:
            raise ResourceExistsError("Image already exists.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(data)

    def download_blob(self) -> LocalBlobDownload:
        if not self.path.is_file():
            raise ResourceNotFoundError("Image not found.")
        return LocalBlobDownload(self.path)


class LocalBlobService:
    def __init__(self, root: Path):
        self.root = root

    def create_container(self, container: str) -> None:
        _safe_path(self.root, container, ".container").parent.mkdir(parents=True, exist_ok=True)

    def get_blob_client(self, container: str, blob: str) -> LocalBlobClient:
        return LocalBlobClient(self.root, container, blob)
