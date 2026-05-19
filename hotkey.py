import time
import threading
from pynput import keyboard


class HotkeyListener:
    """Option key listener with two modes:
    - Hold: hold Option > 300ms → recording starts, release → stops
    - Double-tap: tap Option twice quickly → recording locks on, tap again → stops
    """

    HOLD_THRESHOLD = 0.3
    DOUBLE_TAP_WINDOW = 0.4

    def __init__(self, on_record_start=None, on_record_stop=None):
        self._on_start = on_record_start or (lambda mode: None)
        self._on_stop = on_record_stop or (lambda: None)

        self._option_down_time = 0.0
        self._last_tap_time = 0.0
        self._is_pressed = False
        self._is_locked = False
        self._recording = False
        self._lock = threading.Lock()
        self._hold_timer = None
        self._listener = None

    def _is_option_key(self, key):
        return key in (keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r,
                       keyboard.Key.alt_gr)

    def _fire(self, callback, *args):
        """Fire callback on a new thread to avoid deadlocks."""
        threading.Thread(target=callback, args=args, daemon=True).start()

    def _on_press(self, key):
        if not self._is_option_key(key):
            return

        action = None
        with self._lock:
            if self._is_pressed:
                return
            self._is_pressed = True
            now = time.time()
            self._option_down_time = now

            if self._is_locked and self._recording:
                return

            gap = now - self._last_tap_time
            if gap < self.DOUBLE_TAP_WINDOW and not self._recording:
                self._is_locked = True
                self._recording = True
                self._last_tap_time = 0.0
                action = "double_tap"
            else:
                if self._hold_timer:
                    self._hold_timer.cancel()
                self._hold_timer = threading.Timer(
                    self.HOLD_THRESHOLD, self._hold_triggered
                )
                self._hold_timer.start()

        if action:
            self._fire(self._on_start, action)

    def _hold_triggered(self):
        should_start = False
        with self._lock:
            if self._is_pressed and not self._recording:
                self._recording = True
                should_start = True
        if should_start:
            self._fire(self._on_start, "hold")

    def _on_release(self, key):
        if not self._is_option_key(key):
            return

        should_stop = False
        with self._lock:
            if not self._is_pressed:
                return
            self._is_pressed = False
            now = time.time()
            held_duration = now - self._option_down_time

            if self._hold_timer:
                self._hold_timer.cancel()
                self._hold_timer = None

            if self._is_locked and self._recording:
                # Locked mode: short tap stops recording
                if held_duration < self.HOLD_THRESHOLD:
                    self._is_locked = False
                    self._recording = False
                    self._last_tap_time = 0.0
                    should_stop = True
                # Long press in locked mode = ignore (keep recording)

            elif self._recording:
                # Hold mode: release stops recording
                self._recording = False
                self._last_tap_time = 0.0
                should_stop = True

            else:
                # Short tap, not recording: save for double-tap detection
                self._last_tap_time = now

        if should_stop:
            self._fire(self._on_stop)

    def start(self):
        self._listener = keyboard.Listener(
            on_press=self._on_press, on_release=self._on_release
        )
        self._listener.daemon = True
        self._listener.start()

    def stop(self):
        if self._listener:
            self._listener.stop()
        if self._hold_timer:
            self._hold_timer.cancel()
