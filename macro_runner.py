"""Threaded macro execution with pause-aware countdowns."""

import threading
import time

from pynput.keyboard import Controller, Key, KeyCode
from PySide6.QtCore import QObject, Signal


_SPECIAL_KEYS = {
    "alt": Key.alt,
    "alt_l": Key.alt_l,
    "alt_r": Key.alt_r,
    "backspace": Key.backspace,
    "caps_lock": Key.caps_lock,
    "ctrl": Key.ctrl,
    "ctrl_l": Key.ctrl_l,
    "ctrl_r": Key.ctrl_r,
    "delete": Key.delete,
    "down": Key.down,
    "end": Key.end,
    "enter": Key.enter,
    "esc": Key.esc,
    "home": Key.home,
    "insert": Key.insert,
    "left": Key.left,
    "menu": Key.menu,
    "page_down": Key.page_down,
    "page_up": Key.page_up,
    "right": Key.right,
    "shift": Key.shift,
    "shift_l": Key.shift_l,
    "shift_r": Key.shift_r,
    "space": Key.space,
    "tab": Key.tab,
    "up": Key.up,
}


# Optional platform-specific keys are added only when pynput exposes them.
for _name in ("cmd", "cmd_l", "cmd_r", "media_play_pause", "media_next",
              "media_previous", "media_volume_up", "media_volume_down",
              "media_volume_mute", "num_lock", "pause", "print_screen",
              "scroll_lock"):
    _key = getattr(Key, _name, None)
    if _key is not None:
        _SPECIAL_KEYS[_name] = _key


def to_pynput_key(value):
    """Convert a saved key name into the Key/KeyCode expected by pynput."""
    raw_name = str(value).strip()
    name = raw_name.lower()
    if name in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[name]
    if name.startswith("f") and name[1:].isdigit():
        key = getattr(Key, name, None)
        if key is not None:
            return key
    special = getattr(Key, name, None)
    if special is not None:
        return special
    if len(raw_name) == 1:
        return KeyCode.from_char(raw_name)
    raise ValueError(f"Unsupported key name: {value!r}")


class MacroRunner(QObject):
    tick = Signal(str, float)   # key, seconds remaining
    fired = Signal(str)
    stopped = Signal()

    def __init__(self):
        super().__init__()
        self.keyboard = Controller()
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.threads = []
        self.paused = False
        self.running = False
        self.center_thread = None
        self.center_alternate = True

    def start(self, macros):
        self.stop()
        self.stop_event.clear()
        self.pause_event.set()
        self.paused = False
        self.running = True
        self.threads = []

        for macro in macros:
            if not macro.get("enabled", True):
                continue
            thread = threading.Thread(
                target=self._run_macro, args=(macro,), daemon=True
            )
            thread.start()
            self.threads.append(thread)

    def start_with_center(self, macros, center_config):
        self.start(macros)
        self.center_alternate = True
        self.center_thread = threading.Thread(
            target=self._run_center_auto, args=(center_config,), daemon=True
        )
        self.center_thread.start()
        self.threads.append(self.center_thread)

    def _wait_active_duration(self, duration, signal_key):
        """Wait for duration while excluding time spent paused."""
        remaining = max(0.0, float(duration))
        last = time.monotonic()

        while remaining > 0:
            if self.stop_event.is_set():
                return False

            if self.pause_event.is_set():
                now = time.monotonic()
                remaining -= now - last
                last = now
                if remaining <= 0:
                    break
                self.tick.emit(signal_key, remaining)
            else:
                # Reset the clock while paused so the pause does not consume
                # the remaining delay. The short sleep keeps stop responsive.
                last = time.monotonic()

            time.sleep(0.05)

        return not self.stop_event.is_set()

    def _run_center_auto(self, center_entry):
        try:
            config = center_entry.get("center_config", {})
            interval = max(0.1, float(config.get("interval", 1.0)))
            pattern = config.get("pattern", "Alternate Both")

            while not self.stop_event.is_set():
                if not self._wait_active_duration(interval, "_center_"):
                    return

                if pattern == "Alternate Both":
                    pattern_num = 1 if self.center_alternate else 2
                    self.center_alternate = not self.center_alternate
                elif pattern in ("Only ,.", "Only Left Right"):
                    pattern_num = 1
                else:
                    pattern_num = 2

                if self.pause_event.is_set() and not self.stop_event.is_set():
                    self._fire_center_sequence(pattern_num)
                    self.fired.emit("_center_")
        except Exception as exc:
            print(f"Error in center alignment auto: {exc}")

    def fire_center_alignment(self, pattern_num=1):
        if not self.running or self.stop_event.is_set():
            return
        threading.Thread(
            target=self._fire_center_sequence,
            args=(pattern_num,),
            daemon=True
        ).start()
        self.fired.emit("_center_")

    def _fire_center_sequence(self, pattern_num=1):
        try:
            first, second = (",", ".") if pattern_num == 1 else (".", ",")
            self.keyboard.press(first)
            self.keyboard.release(first)
            time.sleep(0.001)
            self.keyboard.press(second)
            self.keyboard.release(second)
        except Exception as exc:
            print(f"Error firing center sequence: {exc}")

    def _run_macro(self, macro):
        try:
            key = macro["key"]
            delay = max(0.0, float(macro.get("delay", 0.5)))
            repeat = int(macro.get("repeat", -1))
            count = 0
            pynput_key = to_pynput_key(key)

            while repeat < 0 or count < repeat:
                if not self._wait_active_duration(delay, key):
                    return

                if self.stop_event.is_set():
                    return

                try:
                    self.keyboard.press(pynput_key)
                    self.keyboard.release(pynput_key)
                except Exception as exc:
                    print(f"Could not send key {key!r}: {exc}")

                self.fired.emit(key)
                count += 1
        except Exception as exc:
            print(f"Error in macro {macro.get('name', 'unknown')}: {exc}")

    def pause(self):
        if self.running:
            self.paused = True
            self.pause_event.clear()

    def resume(self):
        if self.running:
            self.paused = False
            self.pause_event.set()

    def stop(self):
        self.running = False
        self.stop_event.set()
        self.pause_event.set()

        current = threading.current_thread()
        for thread in self.threads:
            if thread is not current and thread.is_alive():
                thread.join(timeout=1)

        self.threads = []
        self.center_thread = None
        self.center_alternate = True
        self.stopped.emit()
