import sounddevice as sd
import numpy as np
import threading


def _trim_silence(audio, sample_rate, threshold=0.01):
    """Trim trailing silence to prevent Whisper hallucination loops."""
    abs_audio = np.abs(audio)

    loud_indices = np.where(abs_audio > threshold)[0]
    if len(loud_indices) == 0:
        return np.array([], dtype="float32")

    last_loud = loud_indices[-1]
    trim_point = min(last_loud + int(sample_rate * 0.2), len(audio))
    return audio[:trim_point]


_SAMPLE_RATES = [48000, 44100, 24000, 16000, 8000]


def _open_stream(device_index):
    """Try to open an input stream, falling back through sample rates."""
    dev_info = sd.query_devices(device_index, 'input')
    dev_name = dev_info['name']
    default_rate = int(dev_info['default_samplerate'])

    rates_to_try = [default_rate] + [r for r in _SAMPLE_RATES if r != default_rate]

    for rate in rates_to_try:
        try:
            stream = sd.InputStream(
                device=device_index, samplerate=rate, channels=1, dtype="float32"
            )
            stream.start()
            print(f"[recorder] Opened '{dev_name}' at {rate}Hz")
            return stream, rate
        except Exception:
            continue

    raise RuntimeError(f"Could not open '{dev_name}' at any sample rate")


class Recorder:
    def __init__(self, target_rate=16000):
        self.target_rate = target_rate
        self.is_recording = False
        self._lock = threading.Lock()
        self._chunks = []
        self._record_thread = None
        self._device_rate = None

    def _record_loop(self):
        """Continuously read from mic in a blocking loop."""
        try:
            device_index = sd.default.device[0]
            stream, device_rate = _open_stream(device_index)
            self._device_rate = device_rate
            chunk_samples = int(device_rate * 0.1)  # 100ms chunks

            try:
                while self.is_recording:
                    data, overflowed = stream.read(chunk_samples)
                    if overflowed:
                        print("[recorder] overflow")
                    self._chunks.append(data.copy())
            finally:
                stream.stop()
                stream.close()
        except Exception as e:
            print(f"[recorder] Error: {e}")

    def start(self):
        with self._lock:
            if self.is_recording:
                return
            self._chunks = []
            self._device_rate = None
            self.is_recording = True
            self._record_thread = threading.Thread(target=self._record_loop, daemon=True)
            self._record_thread.start()

    def stop(self):
        with self._lock:
            if not self.is_recording:
                return np.array([], dtype="float32"), 0.0
            self.is_recording = False

        self._record_thread.join(timeout=2.0)

        if not self._chunks or not self._device_rate:
            return np.array([], dtype="float32"), 0.0

        audio = np.concatenate(self._chunks, axis=0).flatten()
        device_rate = self._device_rate

        audio = _trim_silence(audio, device_rate)
        if len(audio) == 0:
            return np.array([], dtype="float32"), 0.0

        # Resample to 16kHz for Whisper
        if device_rate != self.target_rate:
            ratio = self.target_rate / device_rate
            n_samples = int(len(audio) * ratio)
            indices = np.linspace(0, len(audio) - 1, n_samples)
            audio = np.interp(indices, np.arange(len(audio)), audio).astype("float32")

        duration = len(audio) / self.target_rate
        return audio, duration


recorder = Recorder()
