import os
import re
import anthropic
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).parent / ".env", override=True)

client = anthropic.Anthropic()


# ---------------------------------------------------------------------------
# Local fast-clean: regex/rules only, no API call  (~5ms instead of ~2s)
# ---------------------------------------------------------------------------

# Filler words/phrases to strip (case-insensitive, whole-word boundaries)
_FILLERS = [
    r"\byou know\b",
    r"\bI mean\b",
    r"\bbasically\b",
    r"(?<=[,.])\s*like\b(?=\s*[,.])",   # "like" only when sandwiched between punctuation (pure filler)
    r"\blike\s*,\s*(?=\b[A-Z])",        # "like, I" at start of clause
    r"\bso\b(?=\s*,)",          # "so," at start of clause
    r"\bso\b(?=\s+(?:um|uh))",  # "so um"
    r"\b[Uu]m\b",
    r"\b[Uu]h\b",
    r"\b[Aa]ctually\b(?=\s*,)", # "actually," as filler
    r"\bright\b(?=\s*[,?])",    # "right," or "right?" as filler tag
    r"\byeah\s+so\b",
    r"\bI guess\b",
    r"\bkind of\b",
    r"\bsort of\b",
]
_FILLER_RE = re.compile("|".join(_FILLERS), re.IGNORECASE)

# Repeated phrases (Whisper sometimes loops)
_REPEAT_RE = re.compile(r'\b(\w[\w\s]{3,50}?)\s*(?:\1\s*){1,}', re.IGNORECASE)


def _fast_clean(text):
    """Local rules-based cleanup — no API call, near-instant."""
    if not text.strip():
        return ""

    out = text

    # 1. Remove filler words
    out = _FILLER_RE.sub("", out)

    # 2. Collapse repeated phrases (Whisper hallucination leftovers)
    out = _REPEAT_RE.sub(r'\1 ', out)

    # 3. Clean up punctuation artifacts from removals
    out = re.sub(r'\s*,\s*,', ',', out)          # double commas
    out = re.sub(r'\s*,\s*\.', '.', out)          # comma before period
    out = re.sub(r',\s*\?', '?', out)            # comma before question mark
    out = re.sub(r',\s*!', '!', out)             # comma before exclamation
    out = re.sub(r'\.(\s*\.)+', '.', out)         # multiple periods
    out = re.sub(r'\s{2,}', ' ', out)             # multiple spaces
    out = re.sub(r'\s+([.,!?])', r'\1', out)      # space before punctuation
    out = re.sub(r'^\s*[,;]\s*', '', out)         # leading comma/semicolon

    # 4. Capitalize first letter of each sentence
    def _cap_first(m):
        return m.group(0).upper()
    out = re.sub(r'(?:^|[.!?]\s+)([a-z])', _cap_first, out)

    # 5. Ensure ends with punctuation
    out = out.strip()
    if out and out[-1] not in '.!?':
        out += '.'

    # 6. Capitalize "I" when standalone
    out = re.sub(r'\bi\b', 'I', out)

    return out.strip()

# --- Voice Fidelity (how close to original words) ---
# 1 = heavy rewrite, 5 = barely touch my words
VOICE_FIDELITY_LABELS = {
    1: "Full Rewrite",
    2: "Moderate Rewrite",
    3: "Light Cleanup",
    4: "Minimal Edits",
    5: "Near Verbatim",
}

VOICE_FIDELITY_INSTRUCTIONS = {
    1: (
        "Freely rewrite the text. Change sentence structure, word choice, and phrasing. "
        "Keep the meaning but make it sound polished and well-written."
    ),
    2: (
        "Moderately rewrite the text. Improve awkward phrasing and restructure clunky sentences, "
        "but keep phrases that already work well."
    ),
    3: (
        "Lightly clean up the text. Fix grammar and punctuation. Remove filler words (um, uh). "
        "Add proper spacing. DO NOT rephrase, reword, or restructure anything. "
        "Keep the speaker's EXACT words, word choices, and sentence structure. "
        "If a sentence is awkward but grammatically fine, leave it exactly as-is."
    ),
    4: (
        "Make minimal edits ONLY. Fix obvious grammar/punctuation mistakes and remove filler words (um, uh). "
        "DO NOT change any words. DO NOT rephrase anything. DO NOT improve phrasing. "
        "The output should be almost identical to the input, just with grammar fixes and fillers removed."
    ),
    5: (
        "Near verbatim. ONLY remove filler words (um, uh) and fix punctuation. "
        "Do not change ANY words. Do not fix grammar. Do not rephrase. "
        "The output must use the speaker's exact words in their exact order."
    ),
}

# --- Restructure Level (how much to reorganize) ---
# 1 = keep original flow, 5 = fully reorganize
RESTRUCTURE_LABELS = {
    1: "Original Flow",
    2: "Minor Reorder",
    3: "Moderate Structure",
    4: "Strong Structure",
    5: "Full Reorganize",
}

RESTRUCTURE_INSTRUCTIONS = {
    1: (
        "Keep the exact order and flow of the original text. Do not move sentences or "
        "paragraphs around. The structure should match how the person spoke."
    ),
    2: (
        "Make minor adjustments to flow. You may combine related sentences that are "
        "next to each other, but don't move ideas to different parts of the text."
    ),
    3: (
        "Moderately restructure for clarity. Group related ideas together. "
        "You may reorder sentences within a paragraph, but keep the overall arc."
    ),
    4: (
        "Strongly restructure the text. Group ideas by topic, add paragraph breaks, "
        "and reorder for logical flow. The result should feel organized and intentional."
    ),
    5: (
        "Fully reorganize the text. Extract all ideas, group them by theme, and present "
        "them in the clearest possible structure. The order may be completely different from the original."
    ),
}

# --- Output Modes ---
_ANTI_AI = (
    "\n\nCRITICAL: You are a TEXT FORMATTER, not a conversational assistant. "
    "The input is raw speech-to-text output that the user DICTATED. "
    "NEVER respond to the content. NEVER answer questions found in the text. "
    "NEVER add your own thoughts, reactions, or commentary. "
    "NEVER say things like 'Got it', 'I understand', 'Sure', 'Here you go'. "
    "The user spoke these words out loud and wants them formatted — not replied to. "
    "Output ONLY the formatted version of what they said."
)

MODES = {
    "clean": {
        "name": "Clean Dictation",
        "prompt": (
            "You are a dictation cleanup tool. The input is raw speech-to-text output.\n"
            "Fix grammar, punctuation, and remove filler words (um, uh, like, you know, so, basically).\n"
            "Remove any repeated phrases or sentences — speech-to-text sometimes loops.\n\n"
            "IMPORTANT PUNCTUATION: The speaker is naturally enthusiastic and high-energy. "
            "When the tone is positive, appreciative, excited, or casually friendly, use exclamation points! "
            "Example: 'Awesome! Thank you so much!' NOT 'Awesome. Thank you so much.' "
            "Periods are only for neutral/factual statements. Default to ! for anything with warmth or energy.\n\n"
            "IMPORTANT FORMATTING: If the speaker lists items using words like 'number one', 'number two', "
            "'first', 'second', 'next', or any sequential pattern, format them as a numbered list "
            "(1. 2. 3.) or bullet points (- ). Detect list intent even when phrasing is casual."
            + _ANTI_AI
        ),
    },
    "kevin": {
        "name": "Kevin Voice",
        "prompt": (
            "You are rewriting dictated text in Kevin's personal voice.\n"
            "Kevin's style: conversational, direct, scrappy, builder-oriented.\n"
            "He writes like he talks — short sentences, no corporate speak, occasional humor.\n"
            "He's a builder and operator. He thinks in systems, ships fast, and values clarity over polish.\n\n"
            "Here are examples of Kevin's actual writing for reference:\n"
            "{KEVIN_VOICE}\n\n"
            "Rewrite the following dictated text in Kevin's voice.\n"
            "Keep all the ideas and meaning. Just make it sound like Kevin wrote it.\n"
            "Remove any repeated phrases — speech-to-text sometimes loops.\n"
            "If the speaker lists items (number one, first, next, etc.), format as a numbered list or bullets."
            + _ANTI_AI
        ),
    },
    "tweet": {
        "name": "Tweet / Post",
        "prompt": (
            "You are compressing dictated text into a social media post.\n"
            "Make it punchy. Under 280 characters if possible, but can go longer for threads.\n"
            "Keep the core insight or opinion. Drop all filler.\n"
            "Use a direct, builder-oriented voice: no corporate speak, no hashtags unless they add real value."
            + _ANTI_AI
        ),
    },
    "email": {
        "name": "Email / DM",
        "prompt": (
            "You are formatting dictated text as a professional but warm email or message.\n"
            "The user SPOKE the content of the email out loud. Your job is to format it as an email.\n"
            "Be clear, concise, and friendly. Not stiff or corporate.\n"
            "Keep all the key points from the dictation.\n"
            "Structure: brief greeting if appropriate, main content, clear next step or sign-off."
            + _ANTI_AI
        ),
    },
    "outline": {
        "name": "Brain Dump → Outline",
        "prompt": (
            "You are organizing messy dictated thoughts into a clean bullet-point outline.\n"
            "Extract the key ideas, group related points, and create a logical structure.\n"
            "Use markdown bullet points (- ) with indentation for sub-points.\n"
            "Keep the person's original ideas — just organize them, don't add new ones."
            + _ANTI_AI
        ),
    },
}

VOICE_FILE = Path(__file__).parent / "kevin_voice.txt"


def _load_kevin_voice():
    if VOICE_FILE.exists():
        return VOICE_FILE.read_text().strip()
    return ""


def clean(raw_text, mode="clean", voice_fidelity=3, restructure_level=1):
    """Clean up dictated text. Uses local fast-clean when possible, Claude API otherwise."""
    if not raw_text.strip():
        return ""

    # --- FAST PATH: local rules only, no API call (~5ms) ---
    # Use when: Clean Dictation mode + high fidelity (4-5) + no restructuring (1)
    # These settings mean "just fix grammar/filler, keep my words" — no AI needed.
    use_fast = (
        mode == "clean"
        and voice_fidelity >= 4
        and restructure_level <= 1
    )
    if use_fast:
        print("[cleaner] ⚡ Fast local clean (no API call)")
        return _fast_clean(raw_text)

    # --- STANDARD PATH: Claude API ---
    mode_config = MODES.get(mode, MODES["clean"])
    system_prompt = mode_config["prompt"]

    if mode == "kevin":
        voice_text = _load_kevin_voice()
        system_prompt = system_prompt.replace("{KEVIN_VOICE}", voice_text)

    # Inject the fidelity and restructure dials into every prompt
    dial_instructions = (
        f"\n\n--- Voice Fidelity: {VOICE_FIDELITY_LABELS[voice_fidelity]} ({voice_fidelity}/5) ---\n"
        f"{VOICE_FIDELITY_INSTRUCTIONS[voice_fidelity]}\n"
        f"\n--- Restructure Level: {RESTRUCTURE_LABELS[restructure_level]} ({restructure_level}/5) ---\n"
        f"{RESTRUCTURE_INSTRUCTIONS[restructure_level]}"
    )
    system_prompt += dial_instructions

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": raw_text}],
    )
    return response.content[0].text


def list_modes():
    return {key: cfg["name"] for key, cfg in MODES.items()}
