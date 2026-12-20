from __future__ import annotations

import logging
import threading
import time
import wave
from typing import List

import numpy as np

logger = logging.getLogger(__name__)

SYSTEM_AUDIO_NAME = "System Audio"
NO_AUDIO_NAME = "None"

try:
    import soundcard as sc
except Exception:  # pragma: no cover
    sc = None

try:
    import sounddevice as sd
except Exception:  # pragma: no cover
    sd = None


def list_audio_sources() -> List[str]:
    sources = [NO_AUDIO_NAME]
    if sc is not None:
        sources.append(SYSTEM_AUDIO_NAME)
    if sd is not None:
        try:
            for idx, dev in enumerate(sd.query_devices()):
                if int(dev.get("max_input_channels", 0)) > 0:
                    sources.append(f"Microphone:{idx}:{dev.get('name', 'Input device')}")
        except Exception:
            pass
    return sources


class AudioRecorder:
    """Record system audio or microphone to a temporary WAV file."""

    def __init__(self, source: str, output_wav: str, samplerate: int = 48000, channels: int = 2) -> None:
        self.source = source
        self.output_wav = output_wav
        self.samplerate = int(samplerate)
        self.channels = int(channels)
        self.last_error: str | None = None
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._thread = threading.Thread(target=self._run, name="AudioRecorder", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)

    def pause(self) -> None:
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def _write_pcm(self, wav_file: wave.Wave_write, data: np.ndarray) -> None:
        if data.size == 0:
            return
        if data.dtype != np.int16:
            data = np.clip(data, -1.0, 1.0)
            data = (data * 32767).astype(np.int16)
        wav_file.writeframes(data.tobytes())

    def _run(self) -> None:
        try:
            with wave.open(self.output_wav, "wb") as wav_file:
                wav_file.setnchannels(self.channels)
                wav_file.setsampwidth(2)
                wav_file.setframerate(self.samplerate)

                if self.source == SYSTEM_AUDIO_NAME:
                    self._record_system_audio(wav_file)
                elif self.source.startswith("Microphone:"):
                    self._record_microphone(wav_file)
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Audio recording failed: %s", exc)

    def _record_system_audio(self, wav_file: wave.Wave_write) -> None:
        if sc is None:
            raise RuntimeError("soundcard is not installed")
        speaker = sc.default_speaker()
        if speaker is None:
            raise RuntimeError("No default speaker found")

        loopbacks = [
            mic for mic in sc.all_microphones(include_loopback=True)
            if getattr(mic, "isloopback", False)
        ]

        microphone = next(
            (mic for mic in loopbacks if mic.id == speaker.id),
            None,
        )

        if microphone is None:
            raise RuntimeError(
                f"No loopback microphone found for default speaker: {speaker.name}"
            )

        logger.info(
            "Recording system audio using loopback device: %s",
            microphone.name,
        )

        with microphone.recorder(
            samplerate=self.samplerate,
            channels=self.channels,
        ) as recorder:
            while not self._stop.is_set():
                data = recorder.record(numframes=int(self.samplerate * 0.1))
                if not self._pause.is_set():
                    self._write_pcm(wav_file, data)
                time.sleep(0.01)

    def _record_microphone(self, wav_file: wave.Wave_write) -> None:
        if sd is None:
            raise RuntimeError("sounddevice is not installed")
        parts = self.source.split(":", 2)
        device_index = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None

        def callback(indata, frames, stream_time, status):  # noqa: ANN001
            if status:
                logger.debug("Microphone status: %s", status)
            if not self._pause.is_set():
                self._write_pcm(wav_file, indata.copy())

        with sd.InputStream(
            device=device_index,
            samplerate=self.samplerate,
            channels=self.channels,
            dtype="float32",
            callback=callback,
            blocksize=int(self.samplerate * 0.1),
        ):
            while not self._stop.is_set():
                time.sleep(0.05)
