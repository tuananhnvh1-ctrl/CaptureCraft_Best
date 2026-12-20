from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict


def timestamp_filename(prefix: str, ext: str) -> str:
    return f"{prefix}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.{ext.lstrip('.')}"


def ensure_dir(path: str | Path) -> Path:
    p = Path(path).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


@dataclass(frozen=True)
class CaptureArea:
    left: int
    top: int
    width: int
    height: int

    @property
    def as_mss(self) -> Dict[str, int]:
        return {
            "left": int(self.left),
            "top": int(self.top),
            "width": int(self.width),
            "height": int(self.height),
        }

    @classmethod
    def from_mss(cls, data: Dict[str, int]) -> "CaptureArea":
        return cls(int(data["left"]), int(data["top"]), int(data["width"]), int(data["height"]))

    def valid(self) -> bool:
        return self.width > 10 and self.height > 10
