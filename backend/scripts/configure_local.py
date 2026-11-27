"""首次创建本应用的私有配置；已有文件保持原字节。"""
import os
from pathlib import Path
import secrets

from dotenv import dotenv_values
from app.core.config import ROOT


def configure(path: Path | None = None):
    path = path or ROOT / '.env'
    if path.exists():
        return False
    password = secrets.token_hex(24)
    generated = {'POSTGRES_PASSWORD': password,
        'DATABASE_URL': f'postgresql+asyncpg://clipper:{password}@127.0.0.1:15435/live_clipper',
        'TEST_DATABASE_URL': f'postgresql+asyncpg://clipper:{password}@127.0.0.1:15435/live_clipper_test',
        'SESSION_SECRET': secrets.token_urlsafe(48), 'BOOTSTRAP_ADMIN_PASSWORD': secrets.token_urlsafe(24)}
    template = ROOT / '.env.example'
    known = dotenv_values(template)
    lines = []
    for line in template.read_text(encoding='utf-8').splitlines():
        key = line.split('=', 1)[0] if '=' in line and not line.startswith('#') else None
        lines.append(f'{key}={generated[key]}' if key in generated else line)
    assert set(generated) <= set(known)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return True


if __name__ == '__main__':
    print('私有配置已创建；请按中文说明填写云配置。' if configure() else '已有配置保持不变。')
