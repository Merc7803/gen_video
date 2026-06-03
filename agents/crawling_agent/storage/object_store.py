from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StoredObject:
    object_key: str
    content_type: str
    sha256: str
    byte_size: int
    storage_backend: str


class LocalObjectStore:
    storage_backend = "local"

    def __init__(self, root_path: str | Path) -> None:
        self.root_path = Path(root_path)

    def put(
        self,
        body: bytes,
        *,
        source_id: str,
        payload_type: str,
        run_id: str,
        content_type: str,
        url: str,
    ) -> StoredObject:
        del url
        checksum = hashlib.sha256(body).hexdigest()
        object_key = "/".join(
            [
                _slug(run_id),
                _slug(source_id),
                _slug(payload_type),
                f"{checksum}{_extension_for(content_type)}",
            ]
        )
        path = self._path_for_key(object_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return StoredObject(
            object_key=object_key,
            content_type=content_type,
            sha256=checksum,
            byte_size=len(body),
            storage_backend=self.storage_backend,
        )

    def _path_for_key(self, object_key: str) -> Path:
        path = (self.root_path / object_key).resolve()
        root = self.root_path.resolve()
        if root != path and root not in path.parents:
            raise ValueError(f"object key escapes store root: {object_key}")
        return path


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return slug or "unknown"


def _extension_for(content_type: str) -> str:
    media_type = content_type.split(";", 1)[0].strip().lower()
    return {
        "application/json": ".json",
        "application/rss+xml": ".xml",
        "application/atom+xml": ".xml",
        "application/xml": ".xml",
        "text/xml": ".xml",
        "text/html": ".html",
    }.get(media_type, ".bin")
