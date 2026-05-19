import json
import time
from datetime import datetime
from pathlib import Path

LOG_DIR = Path(__file__).parent / "logs"
LOG_FILE = LOG_DIR / "transcripts.jsonl"
STATS_FILE = LOG_DIR / "stats.json"


def _ensure_log_dir():
    LOG_DIR.mkdir(exist_ok=True)


def log_dictation(raw_transcript, cleaned_text, mode, voice_fidelity,
                  restructure_level, audio_duration, transcribe_time,
                  cleanup_time, total_time):
    """Log a single dictation event to the JSONL log."""
    _ensure_log_dir()

    entry = {
        "timestamp": datetime.now().isoformat(),
        "raw_transcript": raw_transcript,
        "cleaned_text": cleaned_text,
        "mode": mode,
        "voice_fidelity": voice_fidelity,
        "restructure_level": restructure_level,
        "audio_duration_s": round(audio_duration, 2),
        "transcribe_time_s": round(transcribe_time, 2),
        "cleanup_time_s": round(cleanup_time, 2),
        "total_time_s": round(total_time, 2),
        "raw_word_count": len(raw_transcript.split()),
        "cleaned_word_count": len(cleaned_text.split()),
        "raw_char_count": len(raw_transcript),
        "cleaned_char_count": len(cleaned_text),
    }

    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")

    _update_stats(entry)
    return entry


def _update_stats(entry):
    """Update running stats."""
    stats = load_stats()

    stats["total_dictations"] = stats.get("total_dictations", 0) + 1
    stats["total_audio_seconds"] = round(
        stats.get("total_audio_seconds", 0) + entry["audio_duration_s"], 2
    )
    stats["total_words_spoken"] = (
        stats.get("total_words_spoken", 0) + entry["raw_word_count"]
    )
    stats["total_words_output"] = (
        stats.get("total_words_output", 0) + entry["cleaned_word_count"]
    )

    # Running averages
    n = stats["total_dictations"]
    stats["avg_transcribe_time"] = round(
        ((stats.get("avg_transcribe_time", 0) * (n - 1)) + entry["transcribe_time_s"]) / n, 2
    )
    stats["avg_cleanup_time"] = round(
        ((stats.get("avg_cleanup_time", 0) * (n - 1)) + entry["cleanup_time_s"]) / n, 2
    )
    stats["avg_total_time"] = round(
        ((stats.get("avg_total_time", 0) * (n - 1)) + entry["total_time_s"]) / n, 2
    )
    stats["avg_words_per_dictation"] = round(stats["total_words_spoken"] / n, 1)

    # Mode usage counts
    mode_counts = stats.get("mode_counts", {})
    mode_counts[entry["mode"]] = mode_counts.get(entry["mode"], 0) + 1
    stats["mode_counts"] = mode_counts

    # Track words per minute (speaking rate)
    if entry["audio_duration_s"] > 0:
        wpm = round(entry["raw_word_count"] / (entry["audio_duration_s"] / 60), 1)
        stats["last_wpm"] = wpm
        stats["avg_wpm"] = round(
            ((stats.get("avg_wpm", 0) * (n - 1)) + wpm) / n, 1
        )

    # Compression ratio (how much the text changes)
    if entry["raw_char_count"] > 0:
        ratio = round(entry["cleaned_char_count"] / entry["raw_char_count"], 3)
        stats["last_compression_ratio"] = ratio
        stats["avg_compression_ratio"] = round(
            ((stats.get("avg_compression_ratio", 0) * (n - 1)) + ratio) / n, 3
        )

    # Filler word tracking
    filler_words = ["um", "uh", "like", "you know", "basically", "so", "actually",
                    "kind of", "sort of", "i mean", "right"]
    raw_lower = entry["raw_transcript"].lower()
    filler_count = sum(raw_lower.count(fw) for fw in filler_words)
    stats["total_filler_words"] = stats.get("total_filler_words", 0) + filler_count
    stats["avg_fillers_per_dictation"] = round(stats["total_filler_words"] / n, 1)

    # Track most common starting words (voice pattern)
    words = entry["raw_transcript"].lower().split()
    if words:
        first_word = words[0].strip(".,!?")
        openers = stats.get("opening_words", {})
        openers[first_word] = openers.get(first_word, 0) + 1
        stats["opening_words"] = openers

    stats["last_updated"] = datetime.now().isoformat()

    with open(STATS_FILE, "w") as f:
        json.dump(stats, f, indent=2)


def load_stats():
    """Load current stats."""
    if STATS_FILE.exists():
        with open(STATS_FILE) as f:
            return json.load(f)
    return {}


def load_recent_logs(n=20):
    """Load the most recent N log entries."""
    if not LOG_FILE.exists():
        return []
    entries = []
    with open(LOG_FILE) as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries[-n:]


def print_dashboard():
    """Print a text dashboard of your dictation stats."""
    stats = load_stats()
    if not stats:
        print("No dictation data yet. Start using OpenVoice!")
        return

    print("=" * 60)
    print("  OPENVOICE DASHBOARD")
    print("=" * 60)

    print(f"\n  Total dictations:      {stats.get('total_dictations', 0)}")
    print(f"  Total audio recorded:  {stats.get('total_audio_seconds', 0):.0f}s "
          f"({stats.get('total_audio_seconds', 0) / 60:.1f} min)")
    print(f"  Total words spoken:    {stats.get('total_words_spoken', 0)}")
    print(f"  Total words output:    {stats.get('total_words_output', 0)}")

    print(f"\n  --- Speed ---")
    print(f"  Avg transcribe time:   {stats.get('avg_transcribe_time', 0):.1f}s")
    print(f"  Avg cleanup time:      {stats.get('avg_cleanup_time', 0):.1f}s")
    print(f"  Avg total latency:     {stats.get('avg_total_time', 0):.1f}s")

    print(f"\n  --- Voice Patterns ---")
    print(f"  Avg speaking rate:     {stats.get('avg_wpm', 0):.0f} words/min")
    print(f"  Avg words/dictation:   {stats.get('avg_words_per_dictation', 0):.0f}")
    print(f"  Avg filler words:      {stats.get('avg_fillers_per_dictation', 0):.1f}/dictation")
    print(f"  Total filler words:    {stats.get('total_filler_words', 0)}")
    print(f"  Compression ratio:     {stats.get('avg_compression_ratio', 0):.1%} "
          f"(cleaned/raw)")

    openers = stats.get("opening_words", {})
    if openers:
        top_openers = sorted(openers.items(), key=lambda x: x[1], reverse=True)[:5]
        print(f"\n  --- How You Start ---")
        for word, count in top_openers:
            print(f"    \"{word}\" — {count}x")

    mode_counts = stats.get("mode_counts", {})
    if mode_counts:
        print(f"\n  --- Mode Usage ---")
        for mode, count in sorted(mode_counts.items(), key=lambda x: x[1], reverse=True):
            print(f"    {mode}: {count}x")

    print(f"\n  Last updated: {stats.get('last_updated', 'never')}")
    print("=" * 60)


def print_recent(n=10):
    """Print recent transcripts."""
    entries = load_recent_logs(n)
    if not entries:
        print("No transcripts yet.")
        return

    for i, e in enumerate(entries):
        ts = e["timestamp"][:19].replace("T", " ")
        print(f"\n--- [{ts}] mode={e['mode']} | {e['audio_duration_s']}s audio | "
              f"{e['total_time_s']}s total ---")
        print(f"  RAW:     {e['raw_transcript'][:100]}{'...' if len(e['raw_transcript']) > 100 else ''}")
        print(f"  CLEANED: {e['cleaned_text'][:100]}{'...' if len(e['cleaned_text']) > 100 else ''}")
