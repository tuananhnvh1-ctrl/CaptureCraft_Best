from __future__ import annotations

import logging
from pathlib import Path
import queue
import subprocess
import threading
from typing import Optional

from core.settings import get_log_path

logger = logging.getLogger(__name__)


class FFmpegVideoWriter:
    """Write raw BGRA frames to H.264 MP4 through an ffmpeg pipe."""

    def __init__(self, output_path: str, width: int, height: int, fps: int) -> None:
        self.output_path = output_path
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.process: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._stderr_file = None
        self.write_error = None

    def start(self) -> bool:
        cmd = [
            "ffmpeg",
            "-y",
            "-nostats",
            "-loglevel", "warning",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgra",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            str(self.fps),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-vf",
            "pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:black",
            "-pix_fmt",
            "yuv420p",
            "-movflags", "+faststart",
            self.output_path,
        ]
        try:
            log_path = Path(get_log_path()).with_name("capturecraft.log.ffmpeg")
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self._stderr_file = open(log_path, "ab", buffering=0)
            self._stderr_file.write(
                ("\n=== FFmpeg recording: " + self.output_path + " ===\n").encode("utf-8")
            )
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=self._stderr_file,
            )
            return True
        except Exception as exc:
            logger.warning("Could not start ffmpeg writer: %s", exc)
            if self._stderr_file is not None:
                self._stderr_file.close()
                self._stderr_file = None
            return False

    def start_consuming(self, frame_queue: "queue.Queue[bytes]") -> None:
        if self.process is None or self.process.stdin is None:
            raise RuntimeError("FFmpeg writer must be started before consuming frames")

        def worker() -> None:
            assert self.process is not None and self.process.stdin is not None
            while not self._stop.is_set() or not frame_queue.empty():
                try:
                    frame = frame_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                try:
                    self.process.stdin.write(frame)
                except Exception as exc:
                    self.write_error = str(exc)
                    logger.exception("FFmpeg frame write failed")
                    break
            try:
                self.process.stdin.close()
            except Exception:
                pass

        self._thread = threading.Thread(target=worker, name="FFmpegWriter", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._thread is not None:
                self._thread.join(timeout=60)
                if self._thread.is_alive():
                    if self.process is not None and self.process.poll() is None:
                        self.process.terminate()
                        try:
                            self.process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            self.process.kill()
                            self.process.wait(timeout=5)
                    self._thread.join(timeout=5)
                    raise RuntimeError(
                        "FFmpeg writer thread did not finish. "
                        "Check capturecraft.log.ffmpeg."
                    )

            elif self.process is not None and self.process.stdin is not None:
                self.process.stdin.close()

            if self.process is not None:
                try:
                    self.process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=5)
                    raise RuntimeError(
                        "FFmpeg did not finish normally. "
                        "Check capturecraft.log.ffmpeg."
                    )

                if self.process.returncode != 0:
                    raise RuntimeError(
                        f"FFmpeg exited with code {self.process.returncode}. "
                        "Check capturecraft.log.ffmpeg."
                    )

            if self.write_error:
                raise RuntimeError(
                    "Video frame write failed: " + self.write_error
                )

        finally:
            if self._stderr_file is not None:
                self._stderr_file.close()
                self._stderr_file = None
