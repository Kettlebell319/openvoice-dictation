"""Voice Identity Generator — creates a portable description of your writing voice.

Analyzes your voice examples + dictation history to produce a natural language
voice profile you can copy into any AI tool (ChatGPT, Claude, email assistants, etc.).
"""

import json
import anthropic
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env", override=True)

VOICE_FILE = Path(__file__).parent / "voice_examples.txt"
LOG_FILE = Path(__file__).parent / "logs" / "transcripts.jsonl"
VOICE_ID_FILE = Path(__file__).parent / "voice_identity.md"

client = anthropic.Anthropic()


def _gather_samples():
    """Collect all writing samples from voice file + cleaned dictation outputs."""
    samples = []

    if VOICE_FILE.exists():
        samples.append(("Voice Examples File", VOICE_FILE.read_text().strip()))

    if LOG_FILE.exists():
        cleaned_texts = []
        for line in LOG_FILE.read_text().strip().split("\n"):
            if line:
                entry = json.loads(line)
                cleaned = entry.get("cleaned_text", "").strip()
                if cleaned and len(cleaned) > 20:
                    cleaned_texts.append(cleaned)
        if cleaned_texts:
            recent = cleaned_texts[-50:]
            samples.append(("Recent Dictations", "\n\n---\n\n".join(recent)))

    return samples


def generate():
    """Generate a voice identity description using Claude."""
    samples = _gather_samples()

    if not samples:
        return None

    sample_text = ""
    for label, content in samples:
        sample_text += f"\n\n=== {label} ===\n{content}"

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2048,
        system=(
            "You are a voice analysis expert. The user will provide writing samples "
            "from one person. Your job is to produce a detailed, portable VOICE IDENTITY "
            "document that captures exactly how this person writes.\n\n"
            "The output should be something they can paste into ANY AI tool to make it "
            "write in their voice. It should be specific and actionable — not vague.\n\n"
            "Structure your output EXACTLY like this:\n\n"
            "# Voice Identity\n\n"
            "## Overview\n"
            "2-3 sentences capturing the overall vibe and energy.\n\n"
            "## Tone & Energy\n"
            "- Bullet points about their emotional register, enthusiasm level, warmth\n\n"
            "## Sentence Style\n"
            "- Average length, complexity, punctuation habits\n"
            "- How they start sentences, how they end them\n\n"
            "## Word Choice\n"
            "- Vocabulary level (casual, formal, mixed)\n"
            "- Signature words and phrases they use often\n"
            "- Words they NEVER use\n\n"
            "## Greetings & Sign-offs\n"
            "- How they open messages\n"
            "- How they close messages\n\n"
            "## Structural Patterns\n"
            "- How they organize thoughts\n"
            "- Use of lists, paragraphs, line breaks\n\n"
            "## Punctuation & Formatting\n"
            "- Exclamation points, question marks, em dashes, ellipses\n"
            "- Capitalization habits\n\n"
            "## What to Avoid\n"
            "- Things that would sound wrong in this person's voice\n\n"
            "## Example Prompt\n"
            "Write a short paragraph that could be used as a system prompt, starting with: "
            "\"Write in this voice:\" that captures the essence in a compact form.\n\n"
            "Be SPECIFIC. Use actual examples from their writing. "
            "Don't say 'casual tone' — say exactly what makes it casual. "
            "Don't say 'uses exclamation points' — say how often and in what contexts."
        ),
        messages=[{
            "role": "user",
            "content": f"Here are writing samples from one person. Analyze their voice:\n{sample_text}"
        }],
    )

    voice_id = response.content[0].text

    VOICE_ID_FILE.write_text(voice_id)
    print(f"[voice-id] Saved to {VOICE_ID_FILE}")

    return voice_id


if __name__ == "__main__":
    print("Analyzing your writing voice...\n")
    result = generate()
    if result:
        print(result)
        print(f"\n{'='*60}")
        print(f"Saved to: {VOICE_ID_FILE}")
        print("Copy this into any AI tool to make it write in your voice.")
    else:
        print("No writing samples found. Add examples to voice_examples.txt")
        print("and/or use OpenVoice for some dictations first.")
