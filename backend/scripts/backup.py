"""Private PostgreSQL + media snapshots; restore only to a new *_test database."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from app.core.config import get_settings


def file_fact(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024**2):
            hasher.update(block)
    return {"sha256": hasher.hexdigest(), "size_bytes": path.stat().st_size}


def snapshot_manifest(folder, container, database):
    folder = Path(folder).resolve()
    files = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Snapshot cannot include symlinks")
        if path.is_file() and path.name != "snapshot.json":
            files.append({"path": path.relative_to(folder).as_posix(), **file_fact(path)})
    manifest = {
        "schema": "clip-studio-backup/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "container": container,
        "database": database,
        "files": files,
        "media": {"included": (folder / "media").is_dir(),
                  "file_count": sum(entry["path"].startswith("media/") for entry in files)},
        "consistency": "stop API and worker writes before taking DB and media snapshot",
    }
    (folder / "snapshot.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    return manifest


def verify_snapshot(folder):
    folder = Path(folder).resolve()
    manifest_path = folder / "snapshot.json"
    if manifest_path.is_symlink() or manifest_path.stat().st_size > 4 * 1024**2:
        raise ValueError("Invalid snapshot manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    if manifest.get("schema") != "clip-studio-backup/v1":
        raise ValueError("Unknown snapshot schema")
    media = manifest.get("media", {})
    if media.get("included") is not True or not (folder / "media").is_dir() or (folder / "media").is_symlink():
        raise ValueError("Media directory evidence is missing from snapshot")
    names = set()
    for entry in manifest["files"]:
        name = entry["path"]
        if name in names or "\\" in name or ":" in name or ".." in Path(name).parts:
            raise ValueError("Unsafe snapshot path")
        names.add(name)
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file() or (folder / name).is_symlink():
            raise ValueError("Snapshot path escaped its root")
        if file_fact(path) != {k: entry[k] for k in ("sha256", "size_bytes")}:
            raise ValueError("Snapshot file integrity mismatch")
    if "database.dump" not in names:
        raise ValueError("Missing database dump")
    actual = set()
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Snapshot cannot include symlinks")
        if path.is_file() and path != manifest_path:
            actual.add(path.relative_to(folder).as_posix())
    if media.get("file_count") != sum(name.startswith("media/") for name in names):
        raise ValueError("Media directory evidence does not match files")
    if actual != names:
        raise ValueError("Snapshot includes unlisted or missing files")
    return manifest


def docker_run(args, *, stdin=None, stdout=None):
    result = subprocess.run(
        ["docker", *args], stdin=stdin, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )
    if result.returncode:
        raise RuntimeError("Docker snapshot command failed; no credentials or database output are printed")
    return result.stdout


def check_container(container):
    project = docker_run(
        ["inspect", "--format", '{{index .Config.Labels "com.docker.compose.project"}}', container]
    )
    if project.decode().strip() not in {"live-clipper-dev", "live-clipper-release"}:
        raise ValueError("Only this project's explicitly named database containers are allowed")


def database_command(container, command, *, stdin=None, stdout=None):
    # Credentials stay in the container environment, never in process arguments.
    return docker_run(
        ["exec", "-i", container, "sh", "-c", 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec ' + command],
        stdin=stdin,
        stdout=stdout,
    )


def create_snapshot(folder, container, media_root):
    media_root = Path(media_root)
    if media_root.is_symlink() or not media_root.is_dir():
        raise ValueError("Media root must be an existing readable directory")
    try:
        list(media_root.iterdir())
    except OSError:
        raise ValueError("Media root must be an existing readable directory") from None
    folder, media_root = Path(folder).resolve(), media_root.resolve()
    if folder.exists() or folder.is_relative_to(media_root):
        raise ValueError("Use a new snapshot directory outside the media directory")
    check_container(container)
    folder.mkdir(parents=True, mode=0o700)
    with (folder / "database.dump").open("wb") as out:
        database_command(container, 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc', stdout=out)
    if media_root.is_dir():
        # PrivateStore never creates symlinks. Refuse unexpected ones before copying.
        if any(p.is_symlink() for p in media_root.rglob("*")):
            raise ValueError("Media directory contains a symlink")
        shutil.copytree(media_root, folder / "media")
    return snapshot_manifest(folder, container, "live_clipper")


def restore_snapshot(folder, container, database, media_destination):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,57}_test", database):
        raise ValueError("Restore is restricted to a new database ending in _test")
    manifest = verify_snapshot(folder)
    folder, destination = Path(folder).resolve(), Path(media_destination).resolve()
    if destination.exists() or destination.is_relative_to(folder) or folder.is_relative_to(destination):
        raise ValueError("Restored media must use a new separate directory")
    check_container(container)
    # createdb refuses an existing database; restore never overwrites a business DB.
    database_command(container, 'createdb -U "$POSTGRES_USER" ' + database)
    with (folder / "database.dump").open("rb") as stream:
        database_command(
            container,
            'pg_restore --no-owner --no-acl --exit-on-error -U "$POSTGRES_USER" -d ' + database,
            stdin=stream,
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(folder / "media", destination)
    return {
        "database": database,
        "files_verified": len(manifest["files"]),
        "media_destination": str(destination),
    }


def main(args):
    cfg = get_settings()
    if args.restore_database:
        result = restore_snapshot(args.output, args.container, args.restore_database, args.restore_media)
    else:
        manifest = create_snapshot(args.output, args.container, args.media_root or cfg.media_root)
        result = {"snapshot_created": True, "files": len(manifest["files"]), "contains_private_data": True}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--media-root")
    parser.add_argument("--restore-database")
    parser.add_argument("--restore-media", default=".local/restored-media")
    main(parser.parse_args())
