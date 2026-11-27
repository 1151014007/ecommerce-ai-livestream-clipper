import asyncio
import re
from uuid import uuid4

from app.contracts import DomainError


class TemporaryAudioStore:
    def __init__(self, cfg, sdk=None):
        self.cfg, self.created = cfg, set()
        self.prefix = cfg.tos_prefix.strip("/") + "/temporary/"
        if not self.prefix.startswith("livestream-clipper/") or ".." in self.prefix:
            raise DomainError(422, "storage_prefix", "请使用本项目独立的存储前缀")
        if sdk is None:
            import tos

            sdk = tos.TosClientV2(
                cfg.tos_access_key.get_secret_value(),
                cfg.tos_secret_key.get_secret_value(),
                cfg.tos_endpoint,
                cfg.tos_region,
            )
        self.sdk = sdk

    async def stage(self, path, job_id):
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,100}", str(job_id)) or path.suffix not in {
            ".wav",
            ".mp3",
            ".opus",
        }:
            raise DomainError(422, "storage_input", "临时音频引用不正确")
        key = self.prefix + str(job_id) + "/" + uuid4().hex + path.suffix
        self.created.add(key)
        try:
            await asyncio.to_thread(self.sdk.put_object_from_file, self.cfg.tos_bucket, key, str(path))
            from tos import HttpMethodType

            url = await asyncio.to_thread(
                self.sdk.pre_signed_url, HttpMethodType.Http_Method_Get, self.cfg.tos_bucket, key, expires=300
            )
            return key, url.signed_url
        except Exception:
            raise DomainError(502, "storage_unavailable", "临时存储暂时不可用") from None

    async def remove(self, key):
        if key not in self.created or not key.startswith(self.prefix):
            raise DomainError(403, "storage_cleanup_scope", "只允许清理本次创建的临时对象")
        try:
            await asyncio.to_thread(self.sdk.delete_object, self.cfg.tos_bucket, key)
            self.created.remove(key)
        except Exception:
            raise DomainError(
                502, "storage_cleanup_failed", "临时对象清理失败，请在项目存储前缀下核对"
            ) from None
