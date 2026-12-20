from __future__ import annotations

import logging
import queue
import threading

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class OpenCVVideoWriter:
    """Fallback writer when ffmpeg is not available. Video-only MP4."""

    def __init__(self, output_path: str, width: int, height: int, fps: int) -> None:
        self.output_path = output_path
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._writer: cv2.VideoWriter | None = None
        self._write_error: Exception | None = None
        self._pad_right = self.width % 2
        self._pad_bottom = self.height % 2

    def start(self) -> bool:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        size = (self.width + self._pad_right, self.height + self._pad_bottom)
        self._writer = cv2.VideoWriter(self.output_path, fourcc, self.fps, size)
        if self._writer.isOpened():
            return True
        self._writer.release()
        self._writer = None
        return False

    def start_consuming(self, frame_queue: "queue.Queue[bytes]") -> None:
        if self._writer is None:
            raise RuntimeError("OpenCV writer must be started before consuming frames")

        def worker() -> None:
            assert self._writer is not None
            try:
                while not self._stop.is_set() or not frame_queue.empty():
                    try:
                        data = frame_queue.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    frame = np.frombuffer(data, dtype=np.uint8).reshape((self.height, self.width, 4))
                    bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                    if self._pad_right or self._pad_bottom:
                        bgr = cv2.copyMakeBorder(
                            bgr, 0, self._pad_bottom, 0, self._pad_right, cv2.BORDER_CONSTANT,
                        )
                    self._writer.write(bgr)
            except Exception as exc:
                self._write_error = exc
                logger.exception("Could not write OpenCV frame")
            finally:
                self._writer.release()

        self._thread = threading.Thread(target=worker, name="OpenCVWriter", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=60)
            if self._thread.is_alive():
                raise RuntimeError("OpenCV writer did not finish.")
            if self._write_error is not None:
                raise RuntimeError("OpenCV frame write failed.") from self._write_error
        elif self._writer is not None:
            self._writer.release()
