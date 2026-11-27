import os
from pathlib import Path
from uuid import uuid4

from app.contracts import DomainError


class PrivateStore:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        result = (self.root / key).resolve()
        if not key or Path(key).is_absolute() or not result.is_relative_to(self.root) or result == self.root:
            raise DomainError(422, 'invalid_storage_ref', '无效的文件引用')
        return result

    def write(self, key: str, data: bytes):
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + '.' + uuid4().hex + '.tmp')
        try:
            with temp.open('xb') as file:
                file.write(data)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
