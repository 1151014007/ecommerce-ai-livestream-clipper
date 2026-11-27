"""Create a separate private Docker profile; preserve every existing config."""

import os
from pathlib import Path
import secrets
ROOT = Path(__file__).resolve().parents[2]


def configure(path=None):
    path = Path(path) if path else ROOT / ".local/release.env"
    if path.exists():
        return False
    password = secrets.token_hex(24)
    generated = {
        "POSTGRES_PASSWORD": password,
        "DB_PORT": "15436",
        "WEB_PORT": "18085",
        "DATABASE_URL": f"postgresql+asyncpg://clipper:{password}@127.0.0.1:15436/live_clipper",
        "TEST_DATABASE_URL": f"postgresql+asyncpg://clipper:{password}@127.0.0.1:15436/live_clipper_test",
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "BOOTSTRAP_ADMIN_PASSWORD": secrets.token_urlsafe(24),
    }
    lines = []
    for line in (ROOT / ".env.example").read_text(encoding="utf8").splitlines():
        key = line.split("=", 1)[0] if "=" in line and not line.startswith("#") else None
        lines.append(key + "=" + generated[key] if key in generated else line)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf8") as stream:
        stream.write("\n".join(lines) + "\n")
    return True


if __name__ == "__main__":
    print(
        "Separate Docker profile created; credentials stay in .local/release.env."
        if configure()
        else "Existing Docker profile preserved."
    )
