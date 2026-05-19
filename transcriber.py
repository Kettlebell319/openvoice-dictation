"""Transcriber — persistent MLX Whisper worker for fast transcription.

Keeps the model loaded in a long-running subprocess. First transcription
warms up the model; subsequent ones skip the import/load overhead entirely.
Falls back to one-shot subprocess if the worker dies (e.g. segfault).
"""

import subprocess
import sys
import tempfile
import os
import threading
import numpy as np

MODEL_REPO = "mlx-community/whisper-base.en-mlx"

_PYTHON = sys.executable


class _WhisperWorker:
    """Persistent subprocess that keeps mlx_whisper loaded."""

    def __init__(self):
        self._proc = None
        self._lock = threading.Lock()

    def _start(self):
        if self._proc and self._proc.poll() is None:
            return
        try:
            self._proc = subprocess.Popen(
                [_PYTHON, "-u", "-c", _PERSISTENT_WORKER],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            # Wait for "READY" signal (timeout after 30s for model download)
            import select
            ready, _, _ = select.select([self._proc.stdout], [], [], 30.0)
            if ready:
                line = self._proc.stdout.readline().strip()
                if line != "READY":
                    print(f"[transcriber] Worker failed to start: {line}")
                    self._kill()
            else:
                print("[transcriber] Worker timed out during startup.")
                self._kill()
        except Exception as e:
            print(f"[transcriber] Failed to start worker: {e}")
            self._proc = None

    def transcribe(self, audio_path):
        with self._lock:
            self._start()
            if not self._proc:
                return None

            try:
                self._proc.stdin.write(audio_path + "\n")
                self._proc.stdin.flush()

                # Wait for response with timeout
                import select
                ready, _, _ = select.select([self._proc.stdout], [], [], 120.0)
                if not ready:
                    print("[transcriber] Worker timed out.")
                    self._kill()
                    return None

                line = self._proc.stdout.readline().strip()
                if not line:
                    print("[transcriber] Worker died (empty response).")
                    self._kill()
                    return None
                elif line.startswith("OK:"):
                    return line[3:]
                elif line.startswith("EMPTY:"):
                    return ""
                else:
                    print(f"[transcriber] Worker error: {line}")
                    self._kill()
                    return None
            except (BrokenPipeError, OSError) as e:
                print(f"[transcriber] Worker pipe broken: {e}")
                self._kill()
                return None

    def _kill(self):
        if self._proc:
            try:
                self._proc.kill()
            except:
                pass
            self._proc = None

    def warmup(self):
        with self._lock:
            self._start()


_worker = _WhisperWorker()


def transcribe(audio):
    """Transcribe audio array using the persistent worker."""
    if len(audio) == 0:
        return ""

    energy = np.sqrt(np.mean(audio**2))
    if energy < 0.002:
        print(f"[transcriber] Audio too quiet (energy={energy:.4f}), skipping.")
        return ""

    tmp = tempfile.NamedTemporaryFile(suffix=".npy", delete=False)
    try:
        np.save(tmp.name, audio)
        tmp.close()

        # Try persistent worker first
        result = _worker.transcribe(tmp.name)

        # If worker failed, fall back to one-shot subprocess
        if result is None:
            print("[transcriber] Worker unavailable, falling back to one-shot subprocess.")
            result = _oneshot_transcribe(tmp.name)

        if result is None:
            return ""

        text = result.strip()
        text = _deduplicate(text)

        if energy < 0.003 and len(text) > 50:
            print(f"[transcriber] Likely hallucination (low energy={energy:.4f}, long text). Skipping.")
            return ""

        return text

    except Exception as e:
        print(f"[transcriber] Error: {e}")
        return ""
    finally:
        try:
            os.unlink(tmp.name)
        except:
            pass


def _oneshot_transcribe(audio_path):
    """Fallback: run Whisper in a fresh subprocess (slower but crash-safe)."""
    try:
        result = subprocess.run(
            [_PYTHON, "-c", _ONESHOT_SCRIPT, audio_path, MODEL_REPO],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            stderr = result.stderr.strip()
            if result.returncode == -11:
                print("[transcriber] Whisper segfaulted in fallback.")
            else:
                print(f"[transcriber] Fallback failed (exit {result.returncode}): {stderr[:200]}")
            return None
        return result.stdout.strip()
    except subprocess.TimeoutExpired:
        print("[transcriber] Fallback timed out.")
        return None


def _deduplicate(text):
    """Remove repeated phrases that Whisper sometimes produces."""
    sentences = text.replace(". ", ".\n").split("\n")
    seen = []
    for s in sentences:
        s = s.strip()
        if s and s not in seen:
            seen.append(s)
    return " ".join(seen)


def download_model():
    print(f"Downloading model: {MODEL_REPO}")
    _worker.warmup()
    print("Model downloaded and cached.")


# Persistent worker: stays alive, reads audio paths from stdin, transcribes each one
_PERSISTENT_WORKER = """
import sys
import numpy as np

sys.stderr.write("[whisper-worker] Loading mlx_whisper...\\n")
sys.stderr.flush()
import mlx_whisper

MODEL = "{MODEL}"

sys.stdout.write("READY\\n")
sys.stdout.flush()
sys.stderr.write("[whisper-worker] Ready (model loads on first transcription).\\n")
sys.stderr.flush()

for line in sys.stdin:
    audio_path = line.strip()
    if not audio_path:
        continue
    try:
        audio = np.load(audio_path).astype("float32")
        if len(audio) == 0:
            sys.stdout.write("EMPTY:\\n")
            sys.stdout.flush()
            continue

        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=MODEL,
            language="en",
            condition_on_previous_text=False,
            compression_ratio_threshold=2.0,
            no_speech_threshold=0.5,
        )
        text = result["text"].strip()
        sys.stdout.write("OK:" + text + "\\n")
        sys.stdout.flush()
    except Exception as e:
        sys.stdout.write("ERROR:" + str(e) + "\\n")
        sys.stdout.flush()
""".replace("{MODEL}", MODEL_REPO)

# Fallback one-shot script (same as before)
_ONESHOT_SCRIPT = """
import sys
import numpy as np
import mlx_whisper

audio_path = sys.argv[1]
model_repo = sys.argv[2]

audio = np.load(audio_path).astype("float32")

if len(audio) == 0:
    sys.exit(0)

result = mlx_whisper.transcribe(
    audio,
    path_or_hf_repo=model_repo,
    language="en",
    condition_on_previous_text=False,
    compression_ratio_threshold=2.0,
    no_speech_threshold=0.5,
)

text = result["text"].strip()
print(text)
"""
