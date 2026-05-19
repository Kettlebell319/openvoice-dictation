#!/usr/bin/env python3
"""Test each OpenVoice component independently.

Usage:
    python3 test_pieces.py record          # Test microphone recording
    python3 test_pieces.py transcribe      # Test record + transcription
    python3 test_pieces.py paste           # Test clipboard paste (switch to a text editor!)
    python3 test_pieces.py clean           # Test Claude cleanup on sample text
    python3 test_pieces.py hotkey          # Test Option key detection
    python3 test_pieces.py full            # Test full pipeline (record → transcribe → clean → paste)
    python3 test_pieces.py download-model  # Pre-download the Whisper model
    python3 test_pieces.py dashboard       # View your dictation stats
    python3 test_pieces.py recent          # View recent transcripts
    python3 test_pieces.py voice-id        # Generate your portable Voice Identity
"""

import sys
import time


def test_record():
    from recorder import recorder

    print("Recording... speak now. Press Enter to stop.")
    recorder.start()
    input()
    audio, duration = recorder.stop()
    print(f"Recorded {duration:.1f} seconds of audio, shape: {audio.shape}")
    return audio


def test_transcribe():
    from recorder import recorder
    import transcriber

    print("Recording... speak now. Press Enter to stop.")
    recorder.start()
    input()
    audio, duration = recorder.stop()
    print(f"Recorded {duration:.1f}s. Transcribing...")

    text = transcriber.transcribe(audio)
    print(f"\nRaw transcript:\n{text}")
    return text


def test_paste():
    import paster

    print("You have 3 seconds to click into a text field...")
    time.sleep(3)
    paster.paste("Hello from OpenVoice! 🎤")
    print("Done — check the text field.")


def test_clean():
    from cleaner import clean, list_modes, VOICE_FIDELITY_LABELS, RESTRUCTURE_LABELS

    sample = (
        "so um basically what I'm thinking is that we should like "
        "build this thing where you can just talk into your computer "
        "and it like cleans up what you said and makes it sound better "
        "you know like a dictation tool but smarter um and it would "
        "use AI to like rewrite it in your voice and stuff"
    )

    print(f"Sample input:\n{sample}\n")
    print("=" * 60)

    # Test each mode with default dials
    for mode_key, mode_name in list_modes().items():
        print(f"\n--- {mode_name} ({mode_key}) ---")
        try:
            result = clean(sample, mode=mode_key)
            print(result)
        except Exception as e:
            print(f"ERROR: {e}")

    # Show the dials working — same mode, different fidelity
    print("\n" + "=" * 60)
    print("\nDial test: Clean Dictation at different Voice Fidelity levels:\n")
    for level in [1, 3, 5]:
        label = VOICE_FIDELITY_LABELS[level]
        print(f"--- Fidelity {level}/5 ({label}) ---")
        try:
            result = clean(sample, mode="clean", voice_fidelity=level)
            print(result)
            print()
        except Exception as e:
            print(f"ERROR: {e}\n")

    print("=" * 60)
    print("Done.")


def test_hotkey():
    from hotkey import HotkeyListener

    def on_start(mode):
        print(f"🔴 Recording started ({mode})")

    def on_stop():
        print("⏹  Recording stopped")

    listener = HotkeyListener(on_record_start=on_start, on_record_stop=on_stop)
    listener.start()

    print("Hotkey test running. Try:")
    print("  - Hold Option key for >0.3s then release (hold mode)")
    print("  - Double-tap Option key quickly (lock mode), then single tap to stop")
    print("\nPress Ctrl+C to exit.\n")

    try:
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        listener.stop()
        print("\nDone.")


def test_full():
    from recorder import recorder
    import transcriber
    from cleaner import clean
    import paster

    mode = "clean"
    if len(sys.argv) > 2 and sys.argv[2] in ("clean", "voice", "tweet", "email", "outline"):
        mode = sys.argv[2]

    print(f"Mode: {mode}")
    print("Recording... speak now. Press Enter to stop.")
    recorder.start()
    input()
    audio, duration = recorder.stop()
    print(f"Recorded {duration:.1f}s. Transcribing...")

    raw = transcriber.transcribe(audio)
    print(f"Raw transcript: {raw}")

    print("Cleaning up with Claude...")
    cleaned = clean(raw, mode=mode)
    print(f"Cleaned text: {cleaned}")

    print("\nYou have 3 seconds to click into a text field...")
    time.sleep(3)
    paster.paste(cleaned)
    print("Done — check the text field.")


def test_download_model():
    import transcriber

    transcriber.download_model()


def test_dashboard():
    import logger

    logger.print_dashboard()


def test_recent():
    import logger

    logger.print_recent(20)


def test_voice_id():
    import voice_id

    print("Analyzing your writing voice...\n")
    result = voice_id.generate()
    if result:
        print(result)
        print(f"\n{'='*60}")
        print(f"Saved to: voice_identity.md")
        print("Copy this into any AI tool to make it write in your voice.")
    else:
        print("No writing samples found. Add examples to voice_examples.txt")
        print("and/or use OpenVoice for some dictations first.")


TESTS = {
    "record": test_record,
    "transcribe": test_transcribe,
    "paste": test_paste,
    "clean": test_clean,
    "hotkey": test_hotkey,
    "full": test_full,
    "download-model": test_download_model,
    "dashboard": test_dashboard,
    "recent": test_recent,
    "voice-id": test_voice_id,
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in TESTS:
        print(__doc__)
        sys.exit(1)
    TESTS[sys.argv[1]]()
