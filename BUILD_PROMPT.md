# OpenVoice — Build Prompt

> Give this entire prompt to Claude (or any AI coding assistant) to build OpenVoice from scratch on any Mac with Apple Silicon.

---

## What to Build

Build **OpenVoice**, a Mac menu bar dictation app. The user holds the Option key, speaks, releases the key, and the cleaned-up text is auto-pasted wherever their cursor is. It transcribes locally using MLX Whisper (no cloud transcription), cleans up the text with Claude AI (or a fast local regex path), and pastes the result.

This is an open-source alternative to WisprFlow.

**Core flow:** Hold Option → speak → release Option → text appears where cursor is

**Two recording modes:**
- **Hold mode:** Hold Option > 300ms → recording starts, release → stops
- **Double-tap mode:** Tap Option twice quickly → recording locks on, tap again → stops

**States:** IDLE → RECORDING → PROCESSING → IDLE

---

## Tech Stack

- **Python 3.11+** (Apple Silicon Mac required for MLX)
- **mlx-whisper** — local speech-to-text on Apple Silicon (model: `mlx-community/whisper-base.en-mlx`)
- **sounddevice** — microphone capture via PortAudio
- **rumps** — macOS menu bar app framework
- **pynput** — keyboard listener for Option key hotkey
- **anthropic** — Claude API for AI text cleanup
- **pyperclip** — clipboard access
- **python-dotenv** — .env file loading
- **PyObjC (AppKit)** — already installed with macOS Python, used for native sounds

**System dependency:** `brew install portaudio`

---

## File Structure

All files in one flat directory. No subdirectories, no packages, no `__init__.py`.

```
OpenVoice/
├── openvoice.py          # Main app: menu bar + hotkey + orchestration
├── recorder.py           # Audio capture (sounddevice)
├── transcriber.py        # Local transcription (persistent MLX Whisper worker)
├── cleaner.py            # Claude API cleanup + local fast-clean path
├── paster.py             # Clipboard copy + AppleScript Cmd+V paste
├── hotkey.py             # Option key listener: hold + double-tap
├── sounds.py             # macOS native sounds (NSSound)
├── logger.py             # JSONL logging + stats tracking
├── dashboard.py          # HTTP server for web dashboard
├── dashboard.html        # Dashboard UI (single-page HTML/CSS/JS)
├── test_pieces.py        # Test each component independently
├── voice_examples.txt    # User's writing style examples (for "Your Voice" mode)
├── .env                  # ANTHROPIC_API_KEY=sk-ant-...
└── requirements.txt      # pip dependencies
```

---

## Critical Lessons Learned (Build These In From the Start)

These are hard-won discoveries from building this. Each one caused hours of debugging. **Do not skip any of them.**

### 1. Persistent Whisper Worker (Speed)

**Problem:** Running MLX Whisper in a fresh subprocess each time takes ~3-4 seconds because it has to spawn Python, import mlx_whisper, and load the model every single time.

**Solution:** Use a persistent subprocess worker that stays alive between transcriptions. The worker starts once, loads the model, then reads audio file paths from stdin and returns transcriptions via stdout. First transcription after app launch is ~1s (model loads), subsequent ones are ~0.05-0.5s.

**Protocol:** Worker prints "READY" when initialized. Parent sends audio path + newline. Worker responds with "OK:{text}", "EMPTY:", or "ERROR:{message}".

**Fallback:** If the persistent worker dies (e.g., segfault on bad audio), fall back to a one-shot subprocess for that transcription, then restart the worker next time.

**Warmup:** Start the worker in a background thread at app launch so the model is pre-loaded before the first recording.

### 2. PortAudio Sample Rate Fallback (AirPods/External Mics)

**Problem:** Different microphones report different native sample rates. AirPods report 24000Hz, MacBook mic reports 48000Hz. PortAudio sometimes can't open the device at its reported default rate (error -9986 / -10851).

**Solution:** Try multiple sample rates in order: `[device_default, 48000, 44100, 24000, 16000, 8000]`. Use the first one that successfully opens. Store the actual rate used and resample to 16kHz for Whisper after recording.

### 3. Blocking Audio Read, Not Callbacks

**Problem:** PortAudio callback-based recording doesn't work reliably when Python is launched from certain contexts (e.g., .app bundles with rumps/NSApplication). Callbacks simply don't fire.

**Solution:** Use `stream.read()` in a blocking loop on a dedicated thread instead of callback-based `InputStream`. Read 100ms chunks (`device_rate * 0.1` samples) in a while loop.

### 4. NSSound for Audio Feedback, Not afplay

**Problem:** Using `subprocess.run(["afplay", ...])` for sound effects is unreliable — sounds get swallowed, delayed, or don't play at all when called from background threads in the app.

**Solution:** Use `AppKit.NSSound` directly. It's native, instant, and reliable:
```python
from AppKit import NSSound
sound = NSSound.soundNamed_("Tink")
sound.setVolume_(1.0)
sound.play()
```

### 5. Anti-AI Response Guardrails in Prompts

**Problem:** When the user dictates something conversational like "Hey, I'd love to chat about the email voice mode", Claude interprets it as a conversation and *responds* ("Got it! I understand you want...") instead of formatting the dictated text.

**Solution:** Every prompt mode needs a strong anti-AI guardrail:
```
CRITICAL: You are a TEXT FORMATTER, not a conversational assistant.
The input is raw speech-to-text output that the user DICTATED.
NEVER respond to the content. NEVER answer questions found in the text.
NEVER add your own thoughts, reactions, or commentary.
NEVER say things like 'Got it', 'I understand', 'Sure', 'Here you go'.
The user spoke these words out loud and wants them formatted — not replied to.
Output ONLY the formatted version of what they said.
```

### 6. Conservative Fidelity Levels

**Problem:** Even "Light Cleanup" and "Minimal Edits" fidelity levels can aggressively rewrite the user's words if the prompt isn't strict enough.

**Solution:** Fidelity levels 3+ need explicit "DO NOT rephrase, DO NOT change words, DO NOT improve phrasing" instructions. The user chose high fidelity because they want their words preserved.

### 7. Paste Permission Detection

**Problem:** macOS randomly revokes Accessibility permissions (especially after updates). The `osascript` keystroke command fails silently — the app thinks it pasted but nothing appears.

**Solution:** Check `osascript` return code and stderr. If it contains "not allowed to send keystrokes", raise an error with a clear message telling the user to toggle Terminal off/on in Accessibility settings. The text is still on the clipboard so the user can manually Cmd+V.

### 8. Trim Trailing Silence

**Problem:** Whisper hallucinates on trailing silence — it generates phantom text from quiet audio.

**Solution:** Trim trailing silence from audio before sending to Whisper. Find the last sample above a threshold (0.01), keep 200ms of padding after it, discard the rest.

### 9. Energy-Based Hallucination Detection

**Problem:** Very quiet audio (ambient noise, accidental recordings) causes Whisper to hallucinate long strings of text.

**Solution:** Calculate RMS energy of the audio. Skip if energy < 0.002 (too quiet for speech). Also flag as hallucination if energy < 0.003 but text is > 50 characters.

### 10. Deduplication

**Problem:** Whisper sometimes produces repeated phrases or sentences in its output.

**Solution:** Split text into sentences, deduplicate while preserving order.

### 11. Fast Local Clean Path

**Problem:** For basic dictation cleanup (fix grammar, remove fillers), calling the Claude API adds 1-3 seconds of latency unnecessarily.

**Solution:** When mode is "clean" AND voice fidelity >= 4 AND restructure level <= 1, skip the API entirely and use a local regex-based cleaner (~0ms). This handles filler word removal, punctuation cleanup, capitalization, and basic formatting.

### 12. Line-Buffered Stdout

**Problem:** When Python isn't connected to a TTY (e.g., launched from .app bundle or redirected to log file), stdout is fully buffered and no log output appears.

**Solution:** Add at the top of the main script:
```python
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)
```

---

## macOS Permissions Required (3)

The app needs these macOS permissions. Check/prompt for them on startup.

1. **Microphone** — Auto-prompted on first mic access. User clicks Allow.
2. **Accessibility** — Manual: System Settings → Privacy & Security → Accessibility → add Terminal.app. Required for the paste keystroke simulation (osascript Cmd+V).
3. **Input Monitoring** — May be needed for pynput on newer macOS. Same path, add Terminal.app.

**Important:** If Accessibility gets revoked (macOS does this randomly), the app will transcribe but not paste. Detect this and show an error.

---

## Architecture Details

### Recording (recorder.py)
- `Recorder` class with `start()` and `stop()` methods
- `start()` spawns a daemon thread that opens an `sd.InputStream` and reads in a blocking loop
- `stop()` sets a flag, joins the thread, concatenates chunks, trims silence, resamples to 16kHz
- Sample rate fallback: tries multiple rates if the default fails
- Returns `(audio_array, duration_seconds)`

### Transcription (transcriber.py)
- Persistent worker subprocess: starts once, stays alive, model stays loaded
- `transcribe(audio_array)` saves to temp .npy file, sends path to worker, gets text back
- Falls back to one-shot subprocess if worker dies
- Energy check, hallucination detection, deduplication

### Cleanup (cleaner.py)
- Two paths: fast local regex (~0ms) or Claude API (~1-3s)
- Fast path: filler removal, punctuation cleanup, capitalization
- Claude path: 5 modes (Clean Dictation, Your Voice, Tweet/Post, Email/DM, Brain Dump → Outline)
- Two dials: Voice Fidelity (1-5, how much to change words) and Restructure Level (1-5, how much to reorganize)
- Every prompt includes anti-AI guardrails

### Pasting (paster.py)
- `pyperclip.copy(text)` then `osascript` to simulate Cmd+V
- Small delay (150ms) between copy and paste for clipboard to settle
- Check return code and detect permission errors

### Hotkey (hotkey.py)
- pynput `Listener` monitors Option key press/release
- Timestamps distinguish hold (>300ms) vs tap vs double-tap (<400ms gap)
- Callbacks fired on new threads to avoid deadlocks with the listener
- Two modes: hold-to-record and double-tap-to-lock

### Sounds (sounds.py)
- Uses `AppKit.NSSound` for native macOS sounds
- "Tink" on recording start, "Glass" on paste done, "Basso" on error
- Set volume to 1.0 explicitly

### Main App (openvoice.py)
- `rumps.App` subclass for menu bar
- Menu bar title: "OV" (idle), "OV●" (recording), "OV…" (processing)
- Menu: status line, mode selector, voice fidelity dial, restructure dial, open dashboard, quit
- Processing runs on background thread
- Whisper worker warms up at startup in background thread
- Mic check on startup to trigger permission dialog

### Logger (logger.py)
- Logs every dictation to `logs/transcripts.jsonl`
- Tracks running stats in `logs/stats.json`
- Records: raw transcript, cleaned text, mode, settings, timing, word counts

### Dashboard (dashboard.py + dashboard.html)
- HTTP server on localhost:5555
- Shows stats, recent transcripts, voice analysis, filler word breakdown
- Voice DNA analysis (energy, sentence length, greeting style, signature phrases)
- Supports adding corrections and importing voice examples

---

## Setup Steps

```bash
# 1. Create project directory
mkdir -p ~/OpenVoice && cd ~/OpenVoice

# 2. Install system dependency
brew install portaudio

# 3. Create virtual environment
python3 -m venv venv
source venv/bin/activate

# 4. Create requirements.txt with: mlx-whisper, sounddevice, numpy, pynput, rumps, pyperclip, anthropic, python-dotenv
pip install -r requirements.txt

# 5. Create .env file
echo "ANTHROPIC_API_KEY=sk-ant-your-key-here" > .env

# 6. Build all files (this prompt tells you what goes in each one)

# 7. Pre-download the Whisper model
python3 test_pieces.py download-model

# 8. Grant permissions
# - Run: python3 openvoice.py
# - Click Allow on the Microphone prompt
# - Go to System Settings → Privacy & Security → Accessibility → add Terminal
# - Go to System Settings → Privacy & Security → Input Monitoring → add Terminal

# 9. Run
python3 openvoice.py
```

---

## Voice Examples File

Create `voice_examples.txt` with real examples of YOUR writing — copy from your texts, emails, Slack messages, tweets. The more examples, the better the "Your Voice" mode works. Format:

```
=== Example: Casual message ===
Hey! Are you free for lunch tomorrow? Let's do 12 if that works for you!

=== Example: Excited update ===
Just shipped the thing! It's ugly but it works. That's the whole game.
```

---

## Build Order

Build and test in this order. Each step should work independently before moving to the next.

1. **recorder.py** → test with `test_pieces.py record`
2. **transcriber.py** (persistent worker) → test with `test_pieces.py transcribe`
3. **paster.py** → test with `test_pieces.py paste`
4. **sounds.py** → test by importing and calling `recording_start()`
5. **cleaner.py** (both fast and API paths) → test with `test_pieces.py clean`
6. **hotkey.py** → test with `test_pieces.py hotkey`
7. **logger.py** → tested implicitly by the full pipeline
8. **openvoice.py** (wires everything together) → `python3 openvoice.py`
9. **dashboard.py + dashboard.html** → `python3 dashboard.py`
10. **test_pieces.py** (build alongside, add subcommands as you go)

---

## What Success Looks Like

- Hold Option, speak for 5 seconds, release Option
- Hear "Tink" when recording starts
- ~1 second later, cleaned text appears wherever your cursor is
- Hear "Glass" sound confirmation
- Menu bar shows OV → OV● → OV… → OV through the states
- Dashboard at localhost:5555 shows the transcription log and stats
