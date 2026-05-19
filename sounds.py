import time
import threading
from AppKit import NSSound


def _play(sound_name, volume=1.0):
    """Play a macOS system sound at full volume."""
    sound = NSSound.soundNamed_(sound_name)
    if sound:
        sound.stop()
        sound.setVolume_(volume)
        sound.play()


def recording_start():
    """Short ping — you're recording."""
    _play("Tink", volume=1.0)


def paste_done():
    """Subtle glass — text was pasted."""
    _play("Glass", volume=1.0)


def error():
    """Something went wrong."""
    _play("Basso", volume=1.0)
