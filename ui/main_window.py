from __future__ import annotations

import json
import logging
import math
import os
import queue
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, Optional

import mss
import mss.tools
from PyQt6.QtCore import QObject, QRect, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from capture.audio_recorder import NO_AUDIO_NAME, AudioRecorder, list_audio_sources
from capture.grabber import FrameGrabber
from capture.window_enum import get_window_rect_under_cursor, list_windows
from core.hotkeys import GlobalHotkeys
from core.settings import SettingsManager
from core.utils import CaptureArea, ensure_dir, ffmpeg_available, timestamp_filename
from recording.ffmpeg_writer import FFmpegVideoWriter
from recording.muxer import mux_av
from recording.opencv_writer import OpenCVVideoWriter
from ui.countdown_overlay import CountdownOverlay
from ui.region_overlay import RegionOverlay

logger = logging.getLogger(__name__)


class HotkeyBridge(QObject):
    start_stop = pyqtSignal()
    pause_resume = pyqtSignal()
    screenshot = pyqtSignal()


class MainWindow(QMainWindow):
    CAPTURE_MODES = ["Full Screen", "Window (list)", "Window (under cursor)", "Region"]

    def __init__(self) -> None:
        super().__init__()
        self.settings = SettingsManager()
        self.setWindowTitle("CaptureCraft")
        self.resize(860, 560)

        self.selected_region: Optional[CaptureArea] = None
        self.frame_queue: "queue.Queue[bytes]" = queue.Queue(maxsize=180)
        self.grabber: Optional[FrameGrabber] = None
        self.writer: Optional[FFmpegVideoWriter | OpenCVVideoWriter] = None
        self.audio: Optional[AudioRecorder] = None
        self.final_video_path: Optional[Path] = None
        self.temp_video_path: Optional[Path] = None
        self.temp_audio_path: Optional[Path] = None
        self.recording = False
        self._stopping = False
        self._countdown_overlay: Optional[CountdownOverlay] = None
        self.paused = False
        self.record_started_at = 0.0
        self.pause_started_at = 0.0
        self.total_pause_seconds = 0.0

        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._update_timer)

        self._build_ui()
        self._setup_tray()
        self._setup_hotkeys()
        self._load_ui_settings()
        self._refresh_monitors()
        self._refresh_windows()
        self._refresh_audio_sources()
        self._update_mode_visibility()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        self.setCentralWidget(central)

        source_group = QGroupBox("Capture source")
        source_layout = QVBoxLayout(source_group)

        row_mode = QHBoxLayout()
        row_mode.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(self.CAPTURE_MODES)
        self.mode_combo.currentTextChanged.connect(self._update_mode_visibility)
        row_mode.addWidget(self.mode_combo, 1)
        source_layout.addLayout(row_mode)

        row_monitor = QHBoxLayout()
        row_monitor.addWidget(QLabel("Monitor:"))
        self.monitor_combo = QComboBox()
        row_monitor.addWidget(self.monitor_combo, 1)
        source_layout.addLayout(row_monitor)

        row_window = QHBoxLayout()
        row_window.addWidget(QLabel("Window:"))
        self.window_combo = QComboBox()
        row_window.addWidget(self.window_combo, 1)
        self.refresh_windows_btn = QPushButton("Refresh")
        self.refresh_windows_btn.clicked.connect(self._refresh_windows)
        row_window.addWidget(self.refresh_windows_btn)
        source_layout.addLayout(row_window)

        row_region = QHBoxLayout()
        self.region_btn = QPushButton("Select region")
        self.region_btn.clicked.connect(self._select_region)
        self.region_label = QLabel("No region selected")
        row_region.addWidget(self.region_btn)
        row_region.addWidget(self.region_label, 1)
        source_layout.addLayout(row_region)
        root.addWidget(source_group)

        settings_group = QGroupBox("Recording settings")
        settings_layout = QVBoxLayout(settings_group)

        row_output = QHBoxLayout()
        row_output.addWidget(QLabel("Output folder:"))
        self.output_edit = QLineEdit()
        row_output.addWidget(self.output_edit, 1)
        self.browse_btn = QPushButton("Browse")
        self.browse_btn.clicked.connect(self._browse_output_dir)
        row_output.addWidget(self.browse_btn)
        settings_layout.addLayout(row_output)

        row_fps = QHBoxLayout()
        row_fps.addWidget(QLabel("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 120)
        self.fps_spin.setValue(30)
        row_fps.addWidget(self.fps_spin)
        row_fps.addStretch(1)
        settings_layout.addLayout(row_fps)

        row_audio = QHBoxLayout()
        row_audio.addWidget(QLabel("Audio:"))
        self.audio_combo = QComboBox()
        row_audio.addWidget(self.audio_combo, 1)
        self.refresh_audio_btn = QPushButton("Refresh")
        self.refresh_audio_btn.clicked.connect(self._refresh_audio_sources)
        row_audio.addWidget(self.refresh_audio_btn)
        settings_layout.addLayout(row_audio)

        self.copy_screenshot_cb = QCheckBox("Copy screenshot to clipboard after saving")
        settings_layout.addWidget(self.copy_screenshot_cb)
        root.addWidget(settings_group)

        controls_group = QGroupBox("Controls")
        controls_layout = QVBoxLayout(controls_group)
        self.timer_label = QLabel("00:00")
        self.timer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_label.setStyleSheet("font-size: 34px; font-weight: bold;")
        controls_layout.addWidget(self.timer_label)

        row_buttons = QHBoxLayout()
        self.record_btn = QPushButton("Start recording")
        self.record_btn.clicked.connect(self.toggle_recording)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.setEnabled(False)
        self.screenshot_btn = QPushButton("Screenshot")
        self.screenshot_btn.clicked.connect(self.take_screenshot)
        row_buttons.addWidget(self.record_btn)
        row_buttons.addWidget(self.pause_btn)
        row_buttons.addWidget(self.screenshot_btn)
        controls_layout.addLayout(row_buttons)
        root.addWidget(controls_group)

        hint = QLabel(
            "Hotkeys: Ctrl+Alt+R start/stop · Ctrl+Alt+P pause/resume · Ctrl+Alt+S screenshot"
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(hint)

        self.statusBar().showMessage("Ready")

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(self._make_dot_icon(QColor("gray")))
        menu = QMenu()
        show_action = QAction("Show", self)
        show_action.triggered.connect(self.showNormal)
        screenshot_action = QAction("Screenshot", self)
        screenshot_action.triggered.connect(self.take_screenshot)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(show_action)
        menu.addAction(screenshot_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _setup_hotkeys(self) -> None:
        self.hotkey_bridge = HotkeyBridge()
        self.hotkey_bridge.start_stop.connect(self.toggle_recording)
        self.hotkey_bridge.pause_resume.connect(self.toggle_pause)
        self.hotkey_bridge.screenshot.connect(self.take_screenshot)

        hk = self.settings.get("hotkeys", {})
        self.hotkeys = GlobalHotkeys()
        self.hotkeys.register(hk.get("start_stop", "<ctrl>+<alt>+r"), self.hotkey_bridge.start_stop.emit)
        self.hotkeys.register(hk.get("pause_resume", "<ctrl>+<alt>+p"), self.hotkey_bridge.pause_resume.emit)
        self.hotkeys.register(hk.get("screenshot", "<ctrl>+<alt>+s"), self.hotkey_bridge.screenshot.emit)
        self.hotkeys.start()

    def _make_dot_icon(self, color: QColor) -> QIcon:
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(8, 8, 48, 48)
        painter.end()
        return QIcon(pixmap)

    def _load_ui_settings(self) -> None:
        self.output_edit.setText(str(self.settings.get("output_dir")))
        self.fps_spin.setValue(int(self.settings.get("fps", 30)))
        self.copy_screenshot_cb.setChecked(bool(self.settings.get("copy_screenshot_to_clipboard", False)))
        mode = self.settings.get("capture_mode", "Full Screen")
        if mode in self.CAPTURE_MODES:
            self.mode_combo.setCurrentText(mode)

    def _save_ui_settings(self) -> None:
        self.settings.set("output_dir", self.output_edit.text().strip())
        self.settings.set("fps", int(self.fps_spin.value()))
        self.settings.set("capture_mode", self.mode_combo.currentText())
        self.settings.set("copy_screenshot_to_clipboard", self.copy_screenshot_cb.isChecked())
        if self.monitor_combo.currentData() is not None:
            self.settings.set("monitor_index", int(self.monitor_combo.currentData().get("index", 1)))
        self.settings.set("audio_source", self.audio_combo.currentText())

    def _refresh_monitors(self) -> None:
        current_idx = int(self.settings.get("monitor_index", 1))
        self.monitor_combo.clear()
        try:
            with mss.mss() as sct:
                for idx, monitor in enumerate(sct.monitors):
                    label = "All monitors" if idx == 0 else f"Monitor {idx} ({monitor['width']}x{monitor['height']})"
                    data = dict(monitor)
                    data["index"] = idx
                    self.monitor_combo.addItem(label, data)
                    if idx == current_idx:
                        self.monitor_combo.setCurrentIndex(self.monitor_combo.count() - 1)
        except Exception as exc:
            self.statusBar().showMessage(f"Could not enumerate monitors: {exc}")

    def _refresh_windows(self) -> None:
        self.window_combo.clear()
        windows = list_windows()
        if not windows:
            self.window_combo.addItem("No windows found", None)
            return
        for win in windows:
            title = str(win["title"])
            short_title = title if len(title) <= 90 else title[:87] + "..."
            self.window_combo.addItem(short_title, win)

    def _refresh_audio_sources(self) -> None:
        previous = self.settings.get("audio_source", NO_AUDIO_NAME)
        self.audio_combo.clear()
        sources = list_audio_sources()
        for source in sources:
            self.audio_combo.addItem(source)
        if previous in sources:
            self.audio_combo.setCurrentText(previous)
        else:
            self.audio_combo.setCurrentText(NO_AUDIO_NAME)

    def _update_mode_visibility(self) -> None:
        mode = self.mode_combo.currentText()
        is_full = mode == "Full Screen"
        is_window_list = mode == "Window (list)"
        is_region = mode == "Region"
        self.monitor_combo.setEnabled(is_full)
        self.window_combo.setEnabled(is_window_list)
        self.refresh_windows_btn.setEnabled(is_window_list)
        self.region_btn.setEnabled(is_region)
        self.region_label.setEnabled(is_region)

    def _browse_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose output folder",
            self.output_edit.text(),
            options=(
                QFileDialog.Option.ShowDirsOnly
                | QFileDialog.Option.DontUseNativeDialog
            ),
        )
        if folder:
            self.output_edit.setText(folder)

    # ---------- Capture area ----------
    def _select_region(self) -> None:
        overlay = RegionOverlay()
        overlay.selected.connect(self._on_region_selected)
        overlay.cancelled.connect(lambda: self.statusBar().showMessage("Region selection cancelled"))
        self._region_overlay = overlay
        overlay.show()

    def _on_region_selected(self, rect: QRect) -> None:
        self.selected_region = CaptureArea(rect.left(), rect.top(), rect.width(), rect.height())
        self.region_label.setText(f"{rect.width()} x {rect.height()} at ({rect.left()}, {rect.top()})")
        self.statusBar().showMessage("Region selected")

    def _resolve_capture_area(self) -> Optional[CaptureArea]:
        mode = self.mode_combo.currentText()
        if mode == "Full Screen":
            data = self.monitor_combo.currentData()
            if not data:
                return None
            return CaptureArea.from_mss(data)

        if mode == "Window (list)":
            data = self.window_combo.currentData()
            if not data:
                QMessageBox.warning(self, "No window", "Please choose a valid window or refresh the window list.")
                return None
            return CaptureArea(int(data["left"]), int(data["top"]), int(data["width"]), int(data["height"]))

        if mode == "Window (under cursor)":
            data = get_window_rect_under_cursor()
            if not data:
                QMessageBox.warning(
                    self,
                    "Window pick unavailable",
                    "Window-under-cursor capture works on Windows. Use Region mode on macOS/Linux.",
                )
                return None
            return CaptureArea.from_mss(data)

        if mode == "Region":
            if self.selected_region is None or not self.selected_region.valid():
                QMessageBox.warning(self, "No region", "Please select a region first.")
                return None
            return self.selected_region

        return None

    # ---------- Screenshot ----------
    def take_screenshot(self) -> None:
        if self.recording:
            self.statusBar().showMessage("Screenshot skipped while recording")
            return
        area = self._resolve_capture_area()
        if area is None:
            return
        output_dir = ensure_dir(self.output_edit.text().strip() or Path.home() / "Pictures")
        default_path = output_dir / timestamp_filename("Screenshot", "png")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save screenshot",
            str(default_path),
            "PNG image (*.png);;JPEG image (*.jpg *.jpeg)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path:
            return

        try:
            with mss.mss() as sct:
                shot = sct.grab(area.as_mss)
                ext = Path(path).suffix.lower()
                if ext in {".jpg", ".jpeg"}:
                    image = QImage(shot.bgra, shot.width, shot.height, shot.width * 4, QImage.Format.Format_BGRA8888).copy()
                    image.save(path, "JPEG", 95)
                else:
                    mss.tools.to_png(shot.rgb, shot.size, output=path)
                    image = QImage(shot.bgra, shot.width, shot.height, shot.width * 4, QImage.Format.Format_BGRA8888).copy()

                if self.copy_screenshot_cb.isChecked():
                    QApplication.clipboard().setImage(image)
                self.statusBar().showMessage(f"Screenshot saved: {path}")
                self._toast("Screenshot saved", path)
        except Exception as exc:
            logger.exception("Screenshot failed")
            QMessageBox.critical(self, "Screenshot error", str(exc))

    # ---------- Recording ----------
    def toggle_recording(self) -> None:
        if self.recording:
            self.stop_recording()
        else:
            self.prepare_recording()

    def prepare_recording(self) -> None:
        if self.recording or self._stopping or self._countdown_overlay is not None:
            return
        area = self._resolve_capture_area()
        if area is None:
            return
        try:
            output_dir = ensure_dir(self.output_edit.text().strip() or Path.home() / "Videos" / "CaptureCraft")
        except OSError as exc:
            logger.exception("Could not open recording output directory")
            QMessageBox.critical(self, "Recording error", str(exc))
            return
        self.final_video_path = output_dir / timestamp_filename("Recording", "mp4")
        self._pending_area = area
        overlay = CountdownOverlay(seconds=3)
        overlay.finished.connect(self._start_recording_after_countdown)
        self._countdown_overlay = overlay
        self.record_btn.setEnabled(False)
        self.statusBar().showMessage("Recording starts after countdown...")
        overlay.start()

    def _start_recording_after_countdown(self) -> None:
        self._countdown_overlay = None
        self.record_btn.setEnabled(True)
        area = self._pending_area
        fps = int(self.fps_spin.value())
        assert self.final_video_path is not None

        self.temp_video_path = self.temp_audio_path = None
        try:
            self._save_ui_settings()
            self.frame_queue = queue.Queue(maxsize=180)
            work_dir = Path(tempfile.mkdtemp(prefix="capturecraft_"))
            self.temp_video_path = work_dir / "video.mp4"
            self.temp_audio_path = work_dir / "audio.wav"

            if ffmpeg_available():
                self.writer = FFmpegVideoWriter(str(self.temp_video_path), area.width, area.height, fps)
                if not self.writer.start():
                    self.writer = None

            if self.writer is None:
                self.writer = OpenCVVideoWriter(str(self.temp_video_path), area.width, area.height, fps)
                if not self.writer.start():
                    raise RuntimeError("Could not start FFmpeg or OpenCV video writer.")
                self._toast("OpenCV fallback", "Recording video only. FFmpeg is unavailable.")

            self.writer.start_consuming(self.frame_queue)
            self.grabber = FrameGrabber(area.as_mss, fps, self.frame_queue)
            self.grabber.start()

            audio_source = self.audio_combo.currentText()
            if audio_source != NO_AUDIO_NAME and isinstance(self.writer, FFmpegVideoWriter):
                self.audio = AudioRecorder(audio_source, str(self.temp_audio_path))
                self.audio.start()
        except Exception as exc:
            logger.exception("Start recording failed")
            try:
                self._stop_capture_components()
            except Exception:
                pass  # Component failures are logged by _stop_capture_components.
            self._report_recording_failure(exc)
            return

        self.recording = True
        self.paused = False
        self.record_started_at = time.monotonic()
        self.total_pause_seconds = 0.0
        self.record_btn.setText("Stop recording")
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Pause")
        self._set_controls_enabled(False)
        self.tray.setIcon(self._make_dot_icon(QColor("red")))
        self.ui_timer.start(1000)
        self.statusBar().showMessage(f"Recording: {self.final_video_path}")

    def _verify_video(self, path: Path, *, expect_audio: bool = False) -> None:
        if not path.exists() or path.stat().st_size <= 48:
            raise RuntimeError("Output video is missing or empty")

        probe = shutil.which("ffprobe")
        if probe:
            result = subprocess.run(
                [
                    probe, "-v", "error",
                    "-show_entries", "format=duration:stream=codec_type",
                    "-of", "json", str(path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode:
                raise RuntimeError("MP4 verification failed: " + result.stderr.strip())
            info = json.loads(result.stdout)
            stream_types = {stream.get("codec_type") for stream in info.get("streams", [])}
            duration = float(info.get("format", {}).get("duration", 0))
            if "video" not in stream_types or not math.isfinite(duration) or duration <= 0:
                raise RuntimeError("MP4 has no valid video stream or duration")
            if expect_audio and "audio" not in stream_types:
                raise RuntimeError("MP4 has no audio stream after muxing")

        import cv2

        capture = cv2.VideoCapture(str(path))
        try:
            ok, _ = capture.read()
            if not ok:
                raise RuntimeError("Output video has no readable frame")
        finally:
            capture.release()

    def _stop_capture_components(self) -> None:
        failure = None
        for component in (self.grabber, self.audio, self.writer):
            if component is not None:
                try:
                    component.stop()
                except Exception as exc:
                    logger.exception("Could not stop %s", type(component).__name__)
                    if failure is None:
                        failure = exc
        self.grabber = self.audio = self.writer = None
        if failure is not None:
            raise failure

    def _export_recording(self, use_audio: bool) -> bool:
        """Verify a staged MP4 before giving it the final filename."""
        assert self.final_video_path is not None and self.temp_video_path is not None
        with tempfile.TemporaryDirectory(prefix=".capturecraft-", dir=self.final_video_path.parent) as folder:
            staged = Path(folder) / "recording.mp4"
            audio_failed = False
            if use_audio:
                try:
                    mux_av(str(self.temp_video_path), str(self.temp_audio_path), str(staged))
                    self._verify_video(staged, expect_audio=True)
                except Exception:
                    logger.exception("Mux or mux verification failed; trying video-only export")
                    audio_failed = True
            if not use_audio or audio_failed:
                shutil.copyfile(self.temp_video_path, staged)
                self._verify_video(staged)

            requested = candidate = self.final_video_path
            suffix = 2
            while True:
                try:
                    if os.name == "nt":
                        staged.rename(candidate)  # Windows rename fails if the destination exists.
                    else:
                        os.link(staged, candidate)  # Publish without replacing an existing file.
                    break
                except FileExistsError:
                    candidate = requested.with_stem(f"{requested.stem}_{suffix}")
                    suffix += 1
            self.final_video_path = candidate
        return audio_failed

    def _report_recording_failure(self, exc: Exception) -> None:
        sources = [str(path) for path in (self.temp_video_path, self.temp_audio_path) if path and path.exists()]
        message = str(exc)
        if sources:
            message += "\n\nSource files kept for recovery:\n" + "\n".join(sources)
        self.statusBar().showMessage("Recording failed. Check capturecraft.log")
        QMessageBox.critical(self, "Recording error", message)

    def stop_recording(self) -> None:
        if not self.recording or self._stopping:
            return
        self._stopping = True
        self.statusBar().showMessage("Stopping recording...")
        audio = self.audio
        try:
            self._stop_capture_components()
            assert self.temp_video_path is not None and self.temp_audio_path is not None
            use_audio = audio is not None and self.temp_audio_path.exists() and self.temp_audio_path.stat().st_size > 44
            audio_failed = self._export_recording(use_audio)

            if audio_failed:
                message = f"Audio could not be added. WAV kept at {self.temp_audio_path}"
                self._toast("Video saved without audio", message)
                logger.warning(message)
            elif audio is not None and (audio.last_error or not use_audio):
                self._toast("Audio warning", audio.last_error or "No audio samples were captured.")

            try:
                self.temp_video_path.unlink(missing_ok=True)
                if not audio_failed:
                    self.temp_audio_path.unlink(missing_ok=True)
                    self.temp_video_path.parent.rmdir()
            except OSError:
                logger.warning("Could not remove recording work files", exc_info=True)

            title = "Recording saved without audio" if audio is not None and (audio_failed or not use_audio) else "Recording saved"
            self._toast(title, str(self.final_video_path))
            self.statusBar().showMessage(f"{title}: {self.final_video_path}")
        except Exception as exc:
            logger.exception("Stop recording failed")
            self._report_recording_failure(exc)
        finally:
            self.recording = False
            self._stopping = False
            self.paused = False
            self.ui_timer.stop()
            self.timer_label.setText("00:00")
            self.record_btn.setText("Start recording")
            self.pause_btn.setEnabled(False)
            self.pause_btn.setText("Pause")
            self._set_controls_enabled(True)
            self.tray.setIcon(self._make_dot_icon(QColor("gray")))

    def toggle_pause(self) -> None:
        if not self.recording or self._stopping:
            return
        if not self.paused:
            self.paused = True
            self.pause_started_at = time.monotonic()
            if self.grabber:
                self.grabber.pause()
            if self.audio:
                self.audio.pause()
            self.pause_btn.setText("Resume")
            self.tray.setIcon(self._make_dot_icon(QColor("orange")))
            self.statusBar().showMessage("Recording paused")
        else:
            self.paused = False
            self.total_pause_seconds += time.monotonic() - self.pause_started_at
            if self.grabber:
                self.grabber.resume()
            if self.audio:
                self.audio.resume()
            self.pause_btn.setText("Pause")
            self.tray.setIcon(self._make_dot_icon(QColor("red")))
            self.statusBar().showMessage("Recording resumed")

    def _update_timer(self) -> None:
        if not self.recording:
            self.timer_label.setText("00:00")
            return
        paused_extra = (time.monotonic() - self.pause_started_at) if self.paused else 0.0
        elapsed = max(0, int(time.monotonic() - self.record_started_at - self.total_pause_seconds - paused_extra))
        minutes = elapsed // 60
        seconds = elapsed % 60
        self.timer_label.setText(f"{minutes:02d}:{seconds:02d}")

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.mode_combo.setEnabled(enabled)
        self.monitor_combo.setEnabled(enabled and self.mode_combo.currentText() == "Full Screen")
        self.window_combo.setEnabled(enabled and self.mode_combo.currentText() == "Window (list)")
        self.refresh_windows_btn.setEnabled(enabled and self.mode_combo.currentText() == "Window (list)")
        self.region_btn.setEnabled(enabled and self.mode_combo.currentText() == "Region")
        self.output_edit.setEnabled(enabled)
        self.browse_btn.setEnabled(enabled)
        self.fps_spin.setEnabled(enabled)
        self.audio_combo.setEnabled(enabled)
        self.refresh_audio_btn.setEnabled(enabled)
        self.copy_screenshot_cb.setEnabled(enabled)
        self.screenshot_btn.setEnabled(enabled)

    def _toast(self, title: str, message: str) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 4000)

    def closeEvent(self, event):  # noqa: ANN001
        if self._stopping:
            event.ignore()
            return
        if self.recording:
            answer = QMessageBox.question(
                self,
                "Recording in progress",
                "A recording is in progress. Stop and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.stop_recording()
        self._save_ui_settings()
        if bool(self.settings.get("minimize_to_tray", True)) and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
            self._toast("CaptureCraft", "Still running in the system tray.")
            return
        self.hotkeys.stop()
        event.accept()

    def _quit(self) -> None:
        if self._stopping:
            return
        if self.recording:
            self.stop_recording()
        self.hotkeys.stop()
        QApplication.quit()
