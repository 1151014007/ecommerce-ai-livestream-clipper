from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.contracts import DomainError


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rights(Input):
    status: Literal["review_needed", "self_owned", "license_checked"] = "review_needed"
    author: str = Field(default="", max_length=200)
    source_url: str = Field(default="", max_length=2000)
    license: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=2000)

    @field_validator("source_url")
    @classmethod
    def public_url(cls, value):
        if value:
            from urllib.parse import urlsplit

            parsed = urlsplit(value)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or any(c in value for c in '<>"\r\n\x00')
            ):
                raise ValueError("Source URL must be HTTP(S)")
        return value


class UpdateRights(Input):
    expected_rights_version: int = Field(ge=0)
    rights: Rights


class NewSource(Input):
    name: str = Field(min_length=1, max_length=200)
    mode: Literal["local", "uploaded"]
    filename: str = Field(min_length=1, max_length=200)
    rights: Rights = Field(default_factory=Rights)
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    size_bytes: int | None = Field(default=None, gt=0, le=8 * 1024**3)
    duration_ms: int | None = Field(default=None, gt=0, le=6 * 3600 * 1000)

    @field_validator("filename")
    @classmethod
    def safe_filename(cls, value):
        if any(c in value for c in "/\\\r\n\x00") or value.startswith("."):
            raise ValueError("Filename must be a basename")
        if value.rsplit(".", 1)[-1].lower() not in {"mp4", "mov", "mkv", "webm"}:
            raise ValueError("Unsupported video format")
        return value

    @model_validator(mode="after")
    def local_identity(self):
        if self.mode == "local" and not all([self.sha256, self.size_bytes, self.duration_ms]):
            raise ValueError("Local mode needs a complete file identity")
        return self


class NewUpload(Input):
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision: int = Field(default=0, ge=0)

    @field_validator("size_bytes")
    @classmethod
    def bounded(cls, value):
        if value > 1024**3:
            raise DomainError(413, "upload_too_large", "原视频上传上限为 1 GiB；更大的视频请用本机模式")
        return value


class CompleteUpload(Input):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
