import pyperclip
import subprocess
import time


def paste(text):
    pyperclip.copy(text)
    time.sleep(0.15)
    result = subprocess.run(
        [
            "osascript",
            "-e",
            'tell application "System Events" to keystroke "v" using command down',
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        if "not allowed to send keystrokes" in result.stderr:
            raise RuntimeError(
                "Paste failed — Accessibility permission lost. "
                "Toggle Terminal OFF then ON in System Settings → "
                "Privacy & Security → Accessibility, then restart Terminal."
            )
        raise RuntimeError(f"Paste failed: {result.stderr.strip()}")
