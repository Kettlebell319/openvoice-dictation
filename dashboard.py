#!/usr/bin/env python3
"""OpenVoice Dashboard — visual stats for your dictation history.

Run:  python3 dashboard.py
Open: http://localhost:5555
"""

import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import webbrowser
import threading

LOG_DIR = Path(__file__).parent / "logs"
LOG_FILE = LOG_DIR / "transcripts.jsonl"
STATS_FILE = LOG_DIR / "stats.json"
DASHBOARD_HTML = Path(__file__).parent / "dashboard.html"
VOICE_FILE = Path(__file__).parent / "voice_examples.txt"
PORT = 5555


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/dashboard":
            self._serve_file(DASHBOARD_HTML, "text/html")
        elif self.path == "/api/stats":
            self._serve_json(self._load_stats())
        elif self.path == "/api/logs":
            self._serve_json(self._load_all_logs())
        elif self.path.startswith("/api/logs/recent"):
            try:
                n = int(self.path.split("?n=")[1]) if "?n=" in self.path else 50
            except (ValueError, IndexError):
                n = 50
            self._serve_json(self._load_all_logs()[-n:])
        elif self.path == "/api/voice-analysis":
            self._serve_json(self._voice_analysis())
        elif self.path == "/api/voice-examples":
            self._serve_json({"content": VOICE_FILE.read_text() if VOICE_FILE.exists() else ""})
        elif self.path == "/api/voice-dna":
            self._serve_json(self._voice_dna())
        elif self.path == "/api/voice-identity":
            vi_file = Path(__file__).parent / "voice_identity.md"
            if vi_file.exists():
                self._serve_json({"status": "ok", "content": vi_file.read_text()})
            else:
                self._serve_json({"status": "empty", "content": None})
        else:
            self.send_error(404)

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode()

        if self.path == "/api/voice-correction":
            # Add a correction: "OpenVoice said X, I'd actually say Y"
            data = json.loads(body)
            original = data.get("original", "").strip()
            correction = data.get("correction", "").strip()
            if correction:
                entry = f"\n=== Correction ===\n"
                if original:
                    entry += f"NOT this: {original}\n"
                entry += f"YES this: {correction}\n"
                with open(VOICE_FILE, "a") as f:
                    f.write(entry)
                self._serve_json({"status": "ok", "added": correction})
            else:
                self._serve_json({"status": "error", "message": "No correction provided"})

        elif self.path == "/api/voice-import":
            # Bulk import examples
            data = json.loads(body)
            examples = data.get("examples", "").strip()
            label = data.get("label", "Imported Examples")
            if examples:
                entry = f"\n=== {label} ===\n{examples}\n"
                with open(VOICE_FILE, "a") as f:
                    f.write(entry)
                self._serve_json({"status": "ok", "lines_added": len(examples.splitlines())})
            else:
                self._serve_json({"status": "error", "message": "No examples provided"})

        elif self.path == "/api/voice-identity":
            import voice_id
            try:
                result = voice_id.generate()
                if result:
                    self._serve_json({"status": "ok", "content": result})
                else:
                    self._serve_json({"status": "error", "message": "No writing samples found"})
            except Exception as e:
                self._serve_json({"status": "error", "message": str(e)})

        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _serve_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, path, content_type):
        if not path.exists():
            self.send_error(404, "Dashboard HTML not found")
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _load_stats(self):
        if STATS_FILE.exists():
            return json.loads(STATS_FILE.read_text())
        return {}

    def _load_all_logs(self):
        if not LOG_FILE.exists():
            return []
        entries = []
        for line in LOG_FILE.read_text().strip().split("\n"):
            if line:
                entries.append(json.loads(line))
        return entries

    def _voice_analysis(self):
        logs = self._load_all_logs()
        if not logs:
            return {"patterns": [], "filler_breakdown": {}, "hourly_usage": {}}

        # Filler word breakdown
        filler_words = ["um", "uh", "like", "you know", "basically", "so",
                        "actually", "kind of", "sort of", "i mean", "right"]
        filler_counts = {}
        for fw in filler_words:
            total = sum(e["raw_transcript"].lower().count(fw) for e in logs)
            if total > 0:
                filler_counts[fw] = total

        # Hourly usage pattern
        hourly = {}
        for e in logs:
            hour = e["timestamp"][11:13]
            hourly[hour] = hourly.get(hour, 0) + 1

        # Word frequency (top 30, excluding common words)
        stop_words = {"the", "a", "an", "is", "are", "was", "were", "be", "been",
                      "being", "have", "has", "had", "do", "does", "did", "will",
                      "would", "could", "should", "may", "might", "shall", "can",
                      "to", "of", "in", "for", "on", "with", "at", "by", "from",
                      "as", "into", "through", "during", "before", "after", "and",
                      "but", "or", "nor", "not", "so", "yet", "both", "either",
                      "neither", "each", "every", "all", "any", "few", "more",
                      "most", "other", "some", "such", "no", "only", "own", "same",
                      "than", "too", "very", "just", "about", "up", "out", "if",
                      "then", "that", "this", "it", "i", "you", "he", "she", "we",
                      "they", "me", "him", "her", "us", "them", "my", "your", "his",
                      "its", "our", "their", "what", "which", "who", "whom", "how",
                      "when", "where", "why", "there", "here", "going", "think",
                      "know", "want", "need", "get", "got", "like", "thing", "stuff"}
        word_freq = {}
        for e in logs:
            for word in e["raw_transcript"].lower().split():
                word = word.strip(".,!?;:'\"()-")
                if word and word not in stop_words and len(word) > 2:
                    word_freq[word] = word_freq.get(word, 0) + 1
        top_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:30]

        # Daily word count trend
        daily_words = {}
        for e in logs:
            day = e["timestamp"][:10]
            daily_words[day] = daily_words.get(day, 0) + e["raw_word_count"]

        # Speed trend over time
        speed_trend = []
        for e in logs:
            speed_trend.append({
                "timestamp": e["timestamp"],
                "total_time": e["total_time_s"],
                "transcribe_time": e["transcribe_time_s"],
                "cleanup_time": e["cleanup_time_s"],
            })

        return {
            "filler_breakdown": filler_counts,
            "hourly_usage": hourly,
            "top_words": top_words,
            "daily_words": daily_words,
            "speed_trend": speed_trend,
        }

    def _voice_dna(self):
        """Analyze voice examples + transcripts to build a style profile."""
        import re

        # Combine voice file + all cleaned outputs for analysis
        voice_text = VOICE_FILE.read_text() if VOICE_FILE.exists() else ""
        logs = self._load_all_logs()

        # Pull just the example text blocks (skip headers/rules)
        examples = []
        for line in voice_text.split("\n"):
            if line.startswith("===") or not line.strip():
                continue
            if line.startswith("-") and ("!" in line or "not" in line.lower()):
                continue  # skip rule bullets
            examples.append(line.strip())
        example_text = " ".join(examples)

        # Also pull cleaned outputs from transcripts
        cleaned_texts = [e.get("cleaned_text", "") for e in logs]
        all_text = example_text + " " + " ".join(cleaned_texts)

        if not all_text.strip():
            return {"has_data": False}

        words = all_text.split()
        total_words = len(words)
        sentences = re.split(r'[.!?]+', all_text)
        sentences = [s.strip() for s in sentences if s.strip()]
        total_sentences = max(len(sentences), 1)

        # --- Energy Score (exclamation point ratio) ---
        excl_count = all_text.count("!")
        period_count = all_text.count(".")
        question_count = all_text.count("?")
        total_endings = excl_count + period_count + question_count
        energy_pct = round((excl_count / max(total_endings, 1)) * 100)

        # --- Avg sentence length ---
        avg_sentence_len = round(total_words / total_sentences, 1)

        # --- Greeting style (word-boundary matching) ---
        greetings = {"hey": 0, "hi": 0, "hello": 0, "dear": 0, "dude": 0,
                     "man": 0, "what's up": 0, "yo": 0, "brother": 0}
        lower_text = all_text.lower()
        for g in greetings:
            greetings[g] = len(re.findall(r'\b' + re.escape(g) + r'\b', lower_text))
        top_greetings = sorted(greetings.items(), key=lambda x: x[1], reverse=True)
        top_greetings = [(g, c) for g, c in top_greetings if c > 0][:5]

        # --- Question ratio (how often you ask questions) ---
        question_pct = round((question_count / max(total_endings, 1)) * 100)

        # --- Contraction usage ---
        contractions = ["i'm", "don't", "can't", "it's", "that's", "i'd",
                        "we're", "you're", "let's", "i'll", "won't", "doesn't",
                        "didn't", "there's", "what's", "here's", "i've"]
        contraction_count = sum(lower_text.count(c) for c in contractions)
        contraction_rate = round(contraction_count / max(total_words / 100, 1), 1)

        # --- Signature phrases ---
        phrases = {
            "I think": 0, "I love": 0, "super cool": 0, "that's awesome": 0,
            "let me know": 0, "I'd love to": 0, "what do you think": 0,
            "tell me more": 0, "that's the": 0, "I want to": 0,
            "for sure": 0, "no worries": 0, "drop you into": 0,
            "I totally": 0, "love this": 0, "this is great": 0,
            "happy to": 0, "feel free": 0, "pop on": 0, "jam with": 0,
            "figure out": 0, "build out": 0, "talk through": 0,
            "blown away": 0, "super impressed": 0, "so cool": 0,
        }
        for phrase in phrases:
            phrases[phrase] = lower_text.count(phrase.lower())
        sig_phrases = sorted(phrases.items(), key=lambda x: x[1], reverse=True)
        sig_phrases = [(p, c) for p, c in sig_phrases if c > 0][:12]

        # --- Tone tags ---
        tone_tags = []
        if energy_pct > 40:
            tone_tags.append("High Energy")
        if energy_pct > 60:
            tone_tags.append("Enthusiastic")
        if question_pct > 15:
            tone_tags.append("Curious / Asks Questions")
        if contraction_rate > 5:
            tone_tags.append("Conversational")
        if avg_sentence_len < 15:
            tone_tags.append("Punchy / Short Sentences")
        elif avg_sentence_len < 22:
            tone_tags.append("Natural Flow")
        else:
            tone_tags.append("Detailed / Long-form")

        # Check for builder language
        builder_words = ["build", "ship", "create", "launch", "test", "deploy",
                         "prototype", "MVP", "iterate", "figure out"]
        builder_count = sum(lower_text.count(w.lower()) for w in builder_words)
        if builder_count > 5:
            tone_tags.append("Builder Mindset")

        # Check for warmth
        warmth_words = ["love", "awesome", "amazing", "glad", "appreciate",
                        "thank", "cool", "great", "impressed", "excited"]
        warmth_count = sum(lower_text.count(w) for w in warmth_words)
        if warmth_count > 10:
            tone_tags.append("Warm & Supportive")

        # Check for directness
        direct_words = ["here's", "let me", "I'll", "drop you", "pop on",
                        "what do you", "tell me", "how can I help"]
        direct_count = sum(lower_text.count(w.lower()) for w in direct_words)
        if direct_count > 5:
            tone_tags.append("Direct & Action-Oriented")

        # --- Example count ---
        example_count = voice_text.count("=== Example")

        return {
            "has_data": True,
            "example_count": example_count,
            "total_words_analyzed": total_words,
            "energy_pct": energy_pct,
            "avg_sentence_len": avg_sentence_len,
            "question_pct": question_pct,
            "contraction_rate": contraction_rate,
            "top_greetings": top_greetings,
            "sig_phrases": sig_phrases,
            "tone_tags": tone_tags,
            "punctuation": {
                "exclamation": excl_count,
                "period": period_count,
                "question": question_count,
            },
        }

    def log_message(self, format, *args):
        pass  # suppress request logs


def main():
    server = HTTPServer(("127.0.0.1", PORT), DashboardHandler)
    print(f"OpenVoice Dashboard running at http://localhost:{PORT}")
    print("Press Ctrl+C to stop.\n")

    # Open browser after a short delay
    def open_browser():
        import time
        time.sleep(0.5)
        webbrowser.open(f"http://localhost:{PORT}")
    threading.Thread(target=open_browser, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
        server.shutdown()


if __name__ == "__main__":
    main()
