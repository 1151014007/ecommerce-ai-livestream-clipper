"""Create synthetic timebase fixtures for tests only; never used as showcase footage."""

import subprocess

from app.core.config import ROOT, get_settings


def main():
    cfg = get_settings()
    folder = ROOT / ".local/reference-media"
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            cfg.ffmpeg_bin,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=16000",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-output_ts_offset",
            "5",
            str(folder / "pts-test.mp4"),
        ],
        check=True,
        capture_output=True,
        timeout=20,
    )


if __name__ == "__main__":
    main()
