# OpenVoice

Speech to structured thinking in your personal voice.

Press a key, talk, and get cleaned-up text pasted wherever your cursor is. Not just transcription — it rewrites your messy dictation into clear, usable text using AI. Transcription runs 100% locally on Apple Silicon via MLX Whisper.

**Open-source alternative to WisprFlow.**

## How It Works

1. **Hold Option key** — recording starts, release to stop
2. **Double-tap Option** — recording locks on, tap again to stop
3. Your speech is transcribed locally (Whisper on Apple Silicon — nothing leaves your machine)
4. The transcript is cleaned up by Claude AI in your selected mode
5. The result is pasted wherever your cursor is

Total latency: **~1 second** for basic dictation cleanup.

## Output Modes

- **Clean Dictation** — fix grammar and filler words, keep meaning exact
- **Your Voice** — rewrite in your personal style (learns from your examples)
- **Tweet / Post** — compress to social media format
- **Email / DM** — professional but warm
- **Brain Dump → Outline** — organize messy thoughts into bullet points

## Two Control Dials

- **Voice Fidelity** (1-5) — how much to change your words. 1 = full rewrite, 5 = near verbatim
- **Restructure Level** (1-5) — how much to reorganize. 1 = keep original flow, 5 = full reorganize

Default is Fidelity 4 + Restructure 1, which uses a **fast local cleanup** (no API call, ~0ms) — just fixes grammar and removes filler words.

## Dashboard

Built-in web dashboard at `localhost:5555` with:
- Dictation history and stats
- Filler word breakdown
- Voice DNA analysis (your speaking patterns)
- Speed/latency tracking

## Setup

### Prerequisites

- Mac with Apple Silicon (M1/M2/M3/M4)
- Python 3.11+
- Homebrew
- Anthropic API key ([console.anthropic.com](https://console.anthropic.com))

### Install

```bash
cd ~/OpenVoice

# Install system dependency
brew install portaudio

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install Python packages (~2-3GB for MLX + Whisper)
pip install -r requirements.txt

# Set up your API key
cp .env.example .env
# Edit .env and add your real ANTHROPIC_API_KEY

# Pre-download the Whisper model (~150MB, one-time)
python3 test_pieces.py download-model
```

### macOS Permissions (required)

You need to grant three permissions. Without these, the app will silently fail.

**1. Microphone**
- Granted automatically on first run — click Allow when prompted

**2. Accessibility** (for global hotkeys + paste)
- System Settings → Privacy & Security → Accessibility
- Click + and add your terminal app (Terminal.app, iTerm, etc.)
- Toggle it ON

**3. Input Monitoring** (may be needed on macOS 14+)
- System Settings → Privacy & Security → Input Monitoring
- Add your terminal app and toggle ON

> **If paste stops working:** macOS sometimes revokes Accessibility permissions. Toggle Terminal OFF then ON in Accessibility settings, then restart Terminal.

## Usage

### Run the app

```bash
source venv/bin/activate
python3 openvoice.py
```

"OV" appears in your menu bar. Hold Option to record, release to paste.

### Test individual components

```bash
python3 test_pieces.py record       # Test microphone
python3 test_pieces.py transcribe   # Test record + transcription
python3 test_pieces.py paste        # Test paste (click a text field within 3s)
python3 test_pieces.py clean        # Test Claude cleanup
python3 test_pieces.py hotkey       # Test Option key detection
python3 test_pieces.py full         # Test full pipeline
python3 test_pieces.py dashboard    # View stats in terminal
```

### Personalizing Your Voice

Create `voice_examples.txt` with examples of YOUR actual writing — tweets, emails, Slack messages, texts. The more examples, the better "Your Voice" mode matches your style:

```
=== Example: Casual message ===
Hey! Are you free for lunch tomorrow? Let's do 12 if that works!

=== Example: Work update ===
Just shipped the new feature. It's rough but it works — that's what matters.
```

## Architecture

```
openvoice.py      → Menu bar app + orchestration
recorder.py       → Mic capture (sounddevice, auto sample rate)
transcriber.py    → Persistent MLX Whisper worker (~0.1s per transcription)
cleaner.py        → Local fast-clean + Claude API with 5 modes
paster.py         → Clipboard + AppleScript Cmd+V
hotkey.py         → Option key: hold + double-tap detection
sounds.py         → Native macOS sounds (NSSound)
logger.py         → JSONL logging + stats
dashboard.py/html → Web dashboard at localhost:5555
```

## Build It Yourself

Want to understand how this works or build your own version? See [BUILD_PROMPT.md](BUILD_PROMPT.md) — a comprehensive prompt you can give to any AI coding assistant to build OpenVoice from scratch, including all the hard-won lessons and gotchas.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| "Recording too short" | Hold Option for at least 0.5 seconds |
| Hotkey doesn't work | Check Accessibility + Input Monitoring permissions, restart Terminal |
| Text doesn't paste | Check Accessibility permission — toggle OFF then ON if needed |
| Slow first transcription | Normal — model loads on first use. Pre-cache with `test_pieces.py download-model` |
| "ANTHROPIC_API_KEY not set" | Create `.env` file: `echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env` |
| AirPods not working | App auto-tries multiple sample rates. If it fails, switch to built-in mic |

## License

MIT
