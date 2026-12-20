from __future__ import annotations

import subprocess
from pathlib import Path

from core.settings import get_log_path


def mux_av(video_mp4: str, audio_wav: str, output_mp4: str) -> None:
    Path(output_mp4).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-nostats",
        "-loglevel", "warning",
        "-i",
        video_mp4,
        "-i",
        audio_wav,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-movflags", "+faststart",
        output_mp4,
    ]
    log_path = Path(get_log_path()).with_name("capturecraft.log.ffmpeg")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab", buffering=0) as log:
        log.write(f"\n=== FFmpeg mux: {output_mp4} ===\n".encode("utf-8"))
        subprocess.check_call(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
