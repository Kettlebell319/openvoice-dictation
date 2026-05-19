#!/usr/bin/env python3
"""OpenVoice — speech to structured thinking in your personal voice.

A Mac menu bar app that captures dictation, transcribes locally,
cleans up with Claude AI, and pastes the result wherever your cursor is.
"""

import os
import sys
import threading
import webbrowser

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)
print("[openvoice] Starting up...")
from pathlib import Path
import rumps
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env", override=True)

from recorder import recorder
import transcriber
from cleaner import (
    clean, MODES,
    VOICE_FIDELITY_LABELS, RESTRUCTURE_LABELS,
)
import paster
import sounds
import logger
from hotkey import HotkeyListener
from dashboard import DashboardHandler, PORT

from http.server import HTTPServer


class OpenVoiceApp(rumps.App):
    def __init__(self):
        super().__init__("OpenVoice", title="OV")
        self.state = "idle"
        self.mode = "clean"
        self.voice_fidelity = 4   # 1-5, default: Minimal Edits (enables ⚡ fast local clean)
        self.restructure_level = 1  # 1-5, default: Original Flow
        self._lock = threading.Lock()

        self._build_menu()
        self._check_api_key()
        self._check_mic()
        self._start_dashboard()
        self._warmup_transcriber()

        self.hotkey = HotkeyListener(
            on_record_start=self._on_record_start,
            on_record_stop=self._on_record_stop,
        )
        self.hotkey.start()

    def _warmup_transcriber(self):
        """Start the persistent Whisper worker so the model is pre-loaded."""
        def _warmup():
            import transcriber as t
            t._worker.warmup()
            print("[openvoice] Whisper model pre-loaded and ready.")
        threading.Thread(target=_warmup, daemon=True).start()

    def _start_dashboard(self):
        """Start the dashboard HTTP server in a background thread."""
        def _run_server():
            try:
                server = HTTPServer(("127.0.0.1", PORT), DashboardHandler)
                print(f"[openvoice] Dashboard running at http://localhost:{PORT}")
                server.serve_forever()
            except OSError:
                print(f"[openvoice] Dashboard port {PORT} in use, skipping.")
        threading.Thread(target=_run_server, daemon=True).start()

    def _open_dashboard(self, _):
        webbrowser.open(f"http://localhost:{PORT}")

    def _check_mic(self):
        """Open and immediately close the mic to trigger macOS permission prompt."""
        import sounddevice as sd
        try:
            stream = sd.InputStream(samplerate=16000, channels=1, dtype="float32")
            stream.start()
            stream.stop()
            stream.close()
            print("[openvoice] Microphone access OK.")
        except Exception as e:
            print(f"[openvoice] Microphone error: {e}")
            rumps.alert(
                "OpenVoice — Microphone Access",
                "Could not access the microphone.\n\n"
                "Go to System Settings → Privacy & Security → Microphone\n"
                "and make sure Python or OpenVoice is allowed.",
            )

    def _check_api_key(self):
        if not os.environ.get("ANTHROPIC_API_KEY"):
            rumps.alert(
                "OpenVoice — Missing API Key",
                "Set ANTHROPIC_API_KEY in your .env file.\n\n"
                "echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env",
            )

    def _build_menu(self):
        self.status_item = rumps.MenuItem("Status: Idle", callback=None)
        self.status_item.set_callback(None)

        # Output mode submenu
        mode_items = []
        for key, config in MODES.items():
            item = rumps.MenuItem(config["name"], callback=self._switch_mode)
            item._mode_key = key
            if key == self.mode:
                item.state = True
            mode_items.append(item)
        mode_menu = rumps.MenuItem("Mode")
        for item in mode_items:
            mode_menu.add(item)

        # Voice fidelity submenu (1-5)
        fidelity_menu = rumps.MenuItem("Voice Fidelity")
        for level, label in VOICE_FIDELITY_LABELS.items():
            item = rumps.MenuItem(f"{level} — {label}", callback=self._switch_fidelity)
            item._level = level
            if level == self.voice_fidelity:
                item.state = True
            fidelity_menu.add(item)

        # Restructure level submenu (1-5)
        restructure_menu = rumps.MenuItem("Restructure")
        for level, label in RESTRUCTURE_LABELS.items():
            item = rumps.MenuItem(f"{level} — {label}", callback=self._switch_restructure)
            item._level = level
            if level == self.restructure_level:
                item.state = True
            restructure_menu.add(item)

        dashboard_item = rumps.MenuItem("Open Dashboard", callback=self._open_dashboard)

        self.menu = [
            self.status_item,
            None,
            mode_menu,
            fidelity_menu,
            restructure_menu,
            None,
            dashboard_item,
            None,
        ]

    def _switch_mode(self, sender):
        self.mode = sender._mode_key
        # Update checkmarks in the Mode submenu
        mode_menu = self.menu["Mode"]
        for item in mode_menu.values():
            if hasattr(item, "_mode_key"):
                item.state = item._mode_key == self.mode

    def _switch_fidelity(self, sender):
        self.voice_fidelity = sender._level
        fidelity_menu = self.menu["Voice Fidelity"]
        for item in fidelity_menu.values():
            if hasattr(item, "_level"):
                item.state = item._level == self.voice_fidelity

    def _switch_restructure(self, sender):
        self.restructure_level = sender._level
        restructure_menu = self.menu["Restructure"]
        for item in restructure_menu.values():
            if hasattr(item, "_level"):
                item.state = item._level == self.restructure_level

    def _set_state(self, new_state):
        self.state = new_state
        if new_state == "idle":
            self.title = "OV"
            self.status_item.title = "Status: Idle"
        elif new_state == "recording":
            self.title = "OV●"
            self.status_item.title = "Status: Recording..."
        elif new_state == "processing":
            self.title = "OV…"
            self.status_item.title = "Status: Processing..."

    def _on_record_start(self, mode):
        with self._lock:
            if self.state != "idle":
                return
            self._set_state("recording")
            sounds.recording_start()
            recorder.start()
            print(f"[openvoice] Recording started ({mode})")

    def _on_record_stop(self):
        with self._lock:
            if self.state != "recording":
                return
            audio, duration = recorder.stop()
            if duration < 0.8:
                print(f"[openvoice] Recording too short ({duration:.1f}s), ignoring.")
                self._set_state("idle")
                return
            self._set_state("processing")
            print(f"[openvoice] Recorded {duration:.1f}s. Processing... "
                  f"(mode={self.mode}, fidelity={self.voice_fidelity}, "
                  f"restructure={self.restructure_level})")
            threading.Thread(
                target=self._process, args=(audio,), daemon=True
            ).start()

    def _process(self, audio):
        try:
            import time as _time
            audio_duration = len(audio) / 16000

            t0 = _time.time()
            raw = transcriber.transcribe(audio)
            transcribe_time = _time.time() - t0
            print(f"[openvoice] Transcript ({transcribe_time:.1f}s): {raw}")

            if not raw.strip():
                print("[openvoice] Empty transcript, skipping.")
                self._set_state("idle")
                return

            t1 = _time.time()
            cleaned = clean(
                raw,
                mode=self.mode,
                voice_fidelity=self.voice_fidelity,
                restructure_level=self.restructure_level,
            )
            cleanup_time = _time.time() - t1
            total_time = _time.time() - t0
            print(f"[openvoice] Cleaned ({self.mode}, {cleanup_time:.1f}s): {cleaned}")

            paster.paste(cleaned)
            sounds.paste_done()
            print(f"[openvoice] Pasted. Total: {total_time:.1f}s")

            # Log everything
            logger.log_dictation(
                raw_transcript=raw,
                cleaned_text=cleaned,
                mode=self.mode,
                voice_fidelity=self.voice_fidelity,
                restructure_level=self.restructure_level,
                audio_duration=audio_duration,
                transcribe_time=transcribe_time,
                cleanup_time=cleanup_time,
                total_time=total_time,
            )
        except Exception as e:
            print(f"[openvoice] Error: {e}")
            sounds.error()
            rumps.notification("OpenVoice", "Error", str(e))
        finally:
            self._set_state("idle")


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("WARNING: ANTHROPIC_API_KEY not set. Add it to .env file.")
        print("  echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env\n")

    print("OpenVoice starting...")
    print("  Hold Option key to record (release to stop)")
    print("  Double-tap Option to lock recording (tap again to stop)")
    print()
    print("  Menu bar controls:")
    print("    Mode:            what type of output you want")
    print("    Voice Fidelity:  1=full rewrite ... 5=near verbatim")
    print("    Restructure:     1=keep original flow ... 5=full reorganize")
    print()

    app = OpenVoiceApp()
    app.run()


if __name__ == "__main__":
    main()
