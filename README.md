# CaptureCraft Best

CaptureCraft Best là bản hợp nhất các điểm mạnh của các phiên bản trước: giao diện PyQt6, chọn vùng quay trực quan, chụp màn hình, quay video, âm thanh tuỳ chọn, hotkey toàn cục, system tray, cấu trúc module rõ ràng, FFmpeg làm writer chính và OpenCV làm fallback video-only.

## Tính năng chính

- Chụp màn hình: full screen, cửa sổ, cửa sổ dưới con trỏ, vùng chọn.
- Quay màn hình MP4: ưu tiên FFmpeg H.264, fallback OpenCV nếu máy chưa cài FFmpeg.
- Âm thanh: không âm thanh, system audio hoặc microphone. Audio được ghi WAV tạm rồi mux vào MP4 khi dừng quay.
- UX: countdown 3 giây, timer, pause/resume, thông báo system tray.
- Hotkeys mặc định:
  - Start/Stop: `Ctrl + Alt + R`
  - Pause/Resume: `Ctrl + Alt + P`
  - Screenshot: `Ctrl + Alt + S`
- Settings lưu ở thư mục config của hệ điều hành thông qua `platformdirs`.

## Cài đặt

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

## Cài FFmpeg để quay tốt nhất

Windows: tải FFmpeg, giải nén, thêm thư mục `bin` vào PATH.

macOS:

```bash
brew install ffmpeg
```

Ubuntu/Debian:

```bash
sudo apt install ffmpeg
```

Không có FFmpeg thì app vẫn quay được video-only bằng OpenCV, nhưng sẽ không mux audio.

## Lưu ý nền tảng

- Windows là nền tảng đầy đủ nhất, gồm chọn cửa sổ dưới con trỏ.
- macOS cần cấp quyền Screen Recording và Microphone trong Privacy & Security, sau đó mở lại app.
- Linux tuỳ window manager/Wayland/X11, nếu chọn cửa sổ không ổn thì dùng Region mode.

## Build file .exe bằng PyInstaller

```bash
pip install pyinstaller
pyinstaller pyinstaller.spec
```

File build nằm trong thư mục `dist/`.

## Cấu trúc dự án

```text
CaptureCraft_Best/
├─ app.py
├─ requirements.txt
├─ pyinstaller.spec
├─ README.md
├─ core/
│  ├─ settings.py
│  ├─ utils.py
│  └─ hotkeys.py
├─ ui/
│  ├─ main_window.py
│  ├─ region_overlay.py
│  └─ countdown_overlay.py
├─ capture/
│  ├─ grabber.py
│  ├─ audio_recorder.py
│  └─ window_enum.py
└─ recording/
   ├─ ffmpeg_writer.py
   ├─ opencv_writer.py
   └─ muxer.py
```

## Vì sao bản này tốt hơn bản cũ?

- Bỏ các phần TODO quan trọng, thay bằng luồng chạy thật: chọn nguồn → countdown → grab frame → write video → record audio → mux → lưu file.
- Dùng queue có giới hạn để không bị trễ dồn khi máy yếu.
- Nếu thiếu FFmpeg thì vẫn có OpenCV fallback thay vì crash.
- Settings, logs, hotkeys, tray, overlay được tách module rõ ràng để dễ bảo trì.
- Có kiểm tra lỗi và thông báo cho người dùng thay vì im lặng lỗi.
