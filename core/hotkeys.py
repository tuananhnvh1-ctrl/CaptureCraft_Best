from __future__ import annotations

import logging
from typing import Callable, Dict

logger = logging.getLogger(__name__)

try:
    from pynput import keyboard
except Exception:  # pragma: no cover
    keyboard = None


class GlobalHotkeys:
    """Small wrapper over pynput.keyboard.GlobalHotKeys.

    Combos use pynput format, for example: '<ctrl>+<alt>+r'.
    """

    def __init__(self) -> None:
        self._bindings: Dict[str, Callable[[], None]] = {}
        self._listener = None

    def register(self, combo: str, callback: Callable[[], None]) -> None:
        if combo:
            self._bindings[combo.lower()] = callback

    def start(self) -> bool:
        if keyboard is None or not self._bindings:
            logger.warning("Global hotkeys are unavailable")
            return False
        if self._listener is not None:
            return True
        try:
            self._listener = keyboard.GlobalHotKeys(self._bindings)
            self._listener.start()
            return True
        except Exception as exc:
            logger.warning("Could not start global hotkeys: %s", exc)
            self._listener = None
            return False

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            finally:
                self._listener = None
