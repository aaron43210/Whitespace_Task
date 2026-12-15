# Input and output guards for the GAS level drafting use case
import re

# ICF boundary: coaching, not therapy. These topics are refused, never drafted.
THERAPY_TERMS = ["wellbeing", "well-being", "mental health", "depress", "anxiety", "suicid", "self-harm",
                 "therapy", "therapist", "burnout", "trauma", "grief", "panic", "medication"]
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_PATTERN = re.compile(r"\+?\d[\d\s-]{8,}\d")
OBSERVABLE_WORDS = ["every", "each", "most", "all", "none", "no ", "per", "times", "within", "weekly", "monthly",
                    "week", "month", "quarter", "first time", "%", "out of", "of ", "always", "never", "consistently"]


def check_input(statement, competency):
    """Purpose: refuse inputs outside coaching scope or holding personal data.
    Returns: None when fine, else the reason text."""
    text = (statement + " " + competency).lower()
    for term in THERAPY_TERMS:
        if term in text:
            return "outside coaching scope (ICF boundary): refer to the wellbeing protocol, not AI drafting"
    if EMAIL_PATTERN.search(text) or PHONE_PATTERN.search(text):
        return "goal text contains personal contact data; remove it before drafting"
    return None


def check_output(levels):
    """Purpose: validate the model output.
    Rules: exactly 5 items, one per level -2..+2, ordered, distinct non-empty text <= 300 chars,
    each level observable (a number or a frequency / time word).
    Returns: None when valid, else the first problem found."""
    if not isinstance(levels, list) or len(levels) != 5:
        return "need exactly 5 levels"
    expected = [-2, -1, 0, 1, 2]
    seen_text = set()
    for i in range(5):
        item = levels[i]
        if not isinstance(item, dict) or item.get("level") != expected[i]:
            return "levels must be ordered -2, -1, 0, +1, +2"
        description = item.get("description")
        if not isinstance(description, str) or description.strip() == "" or len(description) > 300:
            return "level " + str(expected[i]) + " text is empty or too long"
        lowered = description.strip().lower()
        if lowered in seen_text:
            return "level texts must be distinct"
        seen_text.add(lowered)
        has_number = any(ch.isdigit() for ch in lowered)
        has_word = any(word in lowered for word in OBSERVABLE_WORDS)
        if not has_number and not has_word:
            return "level " + str(expected[i]) + " is not observable (no number, frequency or time frame)"
    return None
