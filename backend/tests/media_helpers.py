from pathlib import Path
import subprocess


def video(path: Path, cfg, duration=2, width=320, height=180, audio=True):
    command = [cfg.ffmpeg_bin, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
               '-i', f'testsrc2=size={width}x{height}:rate=24']
    if audio:
        command += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000']
    command += ['-t', str(duration), '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p']
    if audio:
        command += ['-c:a', 'aac']
    command += [str(path)]
    subprocess.run(command, check=True, capture_output=True, timeout=20)
    return path.read_bytes()
