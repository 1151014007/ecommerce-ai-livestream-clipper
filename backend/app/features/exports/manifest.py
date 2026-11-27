import hashlib
import html
import io
import json
from pathlib import PurePosixPath
from app.contracts import DomainError

MAX_PACKAGE_BYTES = 250 * 1024**2


def safe_archive_path(value):
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or "\\" in value
        or "\x00" in value
        or ":" in value
        or any(part in {"", "..", "."} for part in value.split("/"))
    ):
        raise DomainError(422, "package_path", "内容包路径无效")
    return value


class LimitedZipSink:
    def __init__(self, file, limit=MAX_PACKAGE_BYTES):
        self.file, self.limit, self.bytes = file, limit, 0

    def write(self, data):
        if self.bytes + len(data) > self.limit:
            raise DomainError(413, "package_too_large", "内容包超过250 MiB限制")
        written = self.file.write(data)
        self.bytes += written
        return written

    def tell(self):
        return self.bytes

    def seek(self, *args):
        raise io.UnsupportedOperation("streaming ZIP")

    def flush(self):
        return self.file.flush()


def file_hash(path):
    sha = hashlib.sha256()
    size = 0
    with path.open("rb") as file:
        while data := file.read(1024**2):
            sha.update(data)
            size += len(data)
    return {"sha256": sha.hexdigest(), "size_bytes": size}


def metadata_files(clip, source_rights):
    doc = clip["document"]
    value = doc["copy"] or " ".join(c["text"] for c in doc["cues"])
    copy = f"# {html.escape(doc['title'])}\n\n{html.escape(value)}\n\n## 素材来源\n\n"
    copy += (
        "\n".join(
            f"{label}：{html.escape(source_rights.get(key, ''))}"
            for key, label in [
                ("author", "作者"),
                ("source_url", "来源"),
                ("license", "许可"),
                ("note", "说明"),
            ]
        )
        + "\n"
    )
    edit = {
        "schema": "live-clip-edit/v1",
        "clip_id": clip["id"],
        "revision_id": clip["revision_id"],
        "revision_hash": clip["document_hash"],
        "document": doc,
    }
    return {
        "copy.md": copy.encode("utf8"),
        "edit.json": json.dumps(edit, ensure_ascii=False, indent=2).encode("utf8"),
    }
