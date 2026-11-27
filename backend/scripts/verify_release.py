"""Offline public-candidate audit, real package decode and optional running-server checks."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import httpx
from dotenv import dotenv_values
from app.core.config import ROOT, Settings, get_settings


def safe_name(name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Unsafe archive path")
    return name


def secret_in_stream(stream, needles):
    tail = b""
    overlap = max((len(n) for n in needles), default=1) - 1
    while block := stream.read(1024**2):
        data = tail + block
        if any(needle in data for needle in needles):
            return True
        tail = data[-overlap:] if overlap else b""
    return False


def scan_public_files(files, secrets):
    needles = [value.encode() for value in secrets if value and len(value) >= 12]
    count = 0
    for item in files:
        path = Path(item)
        if path.is_symlink():
            raise ValueError("Public candidate contains a symlink: " + path.name)
        if not path.is_file():
            continue
        if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
            raise ValueError("Private config entered public candidates: " + path.name)
        with path.open("rb") as stream:
            found = secret_in_stream(stream, needles)
        if path.suffix.lower() == ".zip":
            with ZipFile(path) as archive:
                if sum(i.file_size for i in archive.infolist()) > 250 * 1024**2:
                    raise ValueError("Public archive exceeds audit limit")
                for name in archive.namelist():
                    safe_name(name)
                    with archive.open(name) as stream:
                        found = found or secret_in_stream(stream, needles)
        if found:
            raise ValueError("Sensitive configuration entered public candidates: " + path.name)
        count += 1
    return count


def verify_package(path, ffmpeg_bin=None):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or sum(i.file_size for i in archive.infolist()) > 250 * 1024**2:
            raise ValueError("Duplicate files or oversized package")
        for name in names:
            safe_name(name)
        if archive.getinfo("manifest.json").file_size > 4 * 1024**2:
            raise ValueError("Manifest exceeds limit")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["schema"] != "live-clip-package/v1" or manifest["origin"] != "server":
            raise ValueError("Expected an approved server package")
        expected = {"manifest.json"}
        verified = 0
        temp_parent = ROOT / ".local/release-decode"
        temp_parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=temp_parent) as directory:
            temp = Path(directory).resolve()
            assert temp.is_relative_to(temp_parent.resolve())
            for item in manifest["completed"]:
                if not item.get("approval_id") or item["verification"] != "server_decoded":
                    raise ValueError("Missing exact-version approval")
                for entry in item["files"]:
                    name = safe_name(entry["path"])
                    if name in expected:
                        raise ValueError("Duplicate manifest entry")
                    expected.add(name)
                    hasher, size = hashlib.sha256(), 0
                    video = (
                        temp / ("video-" + str(verified) + ".mp4") if name.endswith("/video.mp4") else None
                    )
                    output = video.open("wb") if video and ffmpeg_bin else None
                    try:
                        with archive.open(name) as stream:
                            while data := stream.read(1024**2):
                                size += len(data)
                                hasher.update(data)
                                if output:
                                    output.write(data)
                    finally:
                        if output:
                            output.close()
                    if hasher.hexdigest() != entry["sha256"] or size != entry["size_bytes"]:
                        raise ValueError("Package integrity mismatch: " + name)
                    if video and ffmpeg_bin:
                        result = subprocess.run(
                            [ffmpeg_bin, "-v", "error", "-xerror", "-i", str(video), "-f", "null", "-"],
                            capture_output=True,
                            timeout=60,
                        )
                        if result.returncode:
                            raise ValueError("Video independent decode failed")
                    verified += 1
        if set(names) != expected:
            raise ValueError("Package includes unlisted files")
        return {
            "completed": len(manifest["completed"]),
            "files": verified,
            "independent_decode": bool(ffmpeg_bin),
        }


def public_candidates():
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
    )
    return [ROOT / name for name in output.decode("utf8").split("\0") if name]


async def verify_http(base, cfg, case_file):
    async with httpx.AsyncClient(base_url=base, timeout=90) as client:
        ready = await client.get("/health/ready")
        ready.raise_for_status()
        assert ready.headers["cross-origin-opener-policy"] == "same-origin"
        assert ready.headers["cross-origin-embedder-policy"] == "require-corp"
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "username": cfg.bootstrap_admin_username,
                "password": cfg.bootstrap_admin_password.get_secret_value(),
            },
        )
        login.raise_for_status()
        settings = await client.get("/api/v1/settings")
        settings.raise_for_status()
        assert not settings.json()["cloud_enabled"]
        result = {"ready": True, "isolation_headers": True}
        if case_file:
            case = json.loads(Path(case_file).read_text(encoding="utf8"))
            exported = await client.get("/api/v1/exports/" + case["export_id"])
            exported.raise_for_status()
            info = exported.json()
            endpoint = "/api/v1/exports/" + info["id"] + "/file"
            partial = await client.get(endpoint, headers={"Range": "bytes=0-31"})
            assert partial.status_code == 206 and len(partial.content) == 32
            hasher, size = hashlib.sha256(), 0
            async with client.stream("GET", endpoint) as response:
                response.raise_for_status()
                async for block in response.aiter_bytes(1024**2):
                    size += len(block)
                    hasher.update(block)
            assert hasher.hexdigest() == info["sha256"] and size == info["size_bytes"]
            result.update(persisted_export=True, range=True, sha256=hasher.hexdigest(), bytes=size)
        return result


async def main(args):
    cfg = Settings(_env_file=Path(args.profile_file)) if args.profile_file else get_settings()
    cfg.validate_runtime()
    values = dotenv_values(args.profile_file or ROOT / ".env")
    secrets = [
        str(v)
        for k, v in values.items()
        if v and any(part in k for part in ("PASSWORD", "SECRET", "API_KEY", "ACCESS_KEY", "SERVICE_TOKEN"))
    ]
    scanned = scan_public_files(public_candidates(), secrets)
    package = verify_package(ROOT / "examples/sj4000-reviewed-clips.zip", cfg.ffmpeg_bin)
    result = {"public_files_scanned": scanned, "example": package, "new_model_calls": 0}
    if args.base_url:
        result["server"] = await verify_http(args.base_url, cfg, args.case)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Audit and decode; never calls AI providers")
    parser.add_argument("--profile-file")
    parser.add_argument("--base-url")
    parser.add_argument("--case")
    asyncio.run(main(parser.parse_args()))
