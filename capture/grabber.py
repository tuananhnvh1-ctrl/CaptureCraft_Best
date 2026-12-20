from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Dict

import mss

logger = logging.getLogger(__name__)


class FrameGrabber:
    """Capture BGRA frames with MSS in a background thread.

    Frames are pushed as raw bytes. If the queue is full, frames are dropped so
    the UI and recorder stay responsive instead of accumulating lag. Counters
    are written to the log when the grabber stops, to diagnose dropped frames.
    """

    def __init__(self, area: Dict[str, int], fps: int, out_queue: "queue.Queue[bytes]") -> None:
        self.area = dict(area)
        self.fps = max(1, min(120, int(fps)))
        self.out_queue = out_queue
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._thread = threading.Thread(target=self._run, name="FrameGrabber", daemon=True)
        self.frames_grabbed = 0
        self.frames_repeated = 0
        self.frames_dropped = 0
        self.max_queue_depth = 0
        self.grab_seconds = 0.0
        self.active_seconds = 0.0
        self._paused_total = 0.0

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)
        grabbed = max(self.frames_grabbed, 1)
        logger.info(
            "Grabber stopped: active=%.2f s, grabbed=%d, repeated=%d, delivered=%d, dropped=%d, "
            "expected_frames=%d, max_queue=%d, avg_grab_ms=%.1f",
            self.active_seconds,
            self.frames_grabbed,
            self.frames_repeated,
            self.frames_grabbed + self.frames_repeated - self.frames_dropped,
            self.frames_dropped,
            round(self.active_seconds * self.fps),
            self.max_queue_depth,
            1000.0 * self.grab_seconds / grabbed,
        )

    def pause(self) -> None:
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def _run(self) -> None:
        period = 1.0 / self.fps
        started = time.perf_counter()
        next_time = started
        paused_since = None
        last_frame = None
        try:
            with mss.mss() as sct:
                while not self._stop.is_set():
                    now = time.perf_counter()
                    if self._pause.is_set():
                        if paused_since is None:
                            paused_since = now
                        self._stop.wait(0.01)
                        continue
                    if paused_since is not None:
                        self._paused_total += now - paused_since
                        paused_since = None
                        next_time = now

                    # Keep a fixed timeline: if capture missed a frame slot,
                    # repeat the last image rather than compressing time.
                    # No repeats are generated for the paused interval.
                    if last_frame is not None and now >= next_time + period:
                        frame = last_frame
                        self.frames_repeated += 1
                    else:
                        t0 = time.perf_counter()
                        shot = sct.grab(self.area)
                        self.grab_seconds += time.perf_counter() - t0
                        frame = shot.bgra
                        last_frame = frame
                        self.frames_grabbed += 1
                    try:
                        self.out_queue.put_nowait(frame)
                        self.max_queue_depth = max(self.max_queue_depth, self.out_queue.qsize())
                    except queue.Full:
                        self.frames_dropped += 1

                    next_time += period
                    sleep_for = next_time - time.perf_counter()
                    if sleep_for > 0:
                        self._stop.wait(sleep_for)
        except Exception as exc:
            logger.exception("Frame grabber failed: %s", exc)
        finally:
            end = time.perf_counter()
            if paused_since is not None:
                self._paused_total += end - paused_since
            self.active_seconds = (end - started) - self._paused_total