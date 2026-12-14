"""Pick per phrase between Apple's live text and Whisper(+vocabulary) — the rule Jadoo uses."""
import re

HINDI = re.compile(r"\b(hai|hain|karo|kar|kya|bhej|bhejo|ko|pe|mein|main|nahi|nahin|aur|batao|ho|jayega|yeh|ye|"
                   r"kal|tak|abhi|thoda|isko|usko|daal|dal|lo|do|na|sab|theek|bhai|kaam|kaise|kab|kyun)\b", re.I)


def is_hinglish(apple_text: str, whisper_text: str) -> bool:
    if re.search(r"[^\x00-\x7F’‘“”—–…]", whisper_text):  # Devanagari/Urdu script: Whisper heard Hindi
        return True
    return len(HINDI.findall(apple_text)) >= 2


def choose(apple_text: str, whisper_text: str, wake=re.compile(r"\b(?:ja+\s?d(?:o+|u+|ue|ew)|judo)\b", re.I)) -> str:
    if not whisper_text.strip() or is_hinglish(apple_text, whisper_text):
        return apple_text
    if len(whisper_text.split()) > 2 * len(apple_text.split()) + 3:
        return apple_text  # far more words than Apple heard: likely invented, not a better hearing
    if wake.search(whisper_text) and not wake.search(apple_text):
        whisper_text = wake.sub("", whisper_text).strip(" ,.")  # the vocabulary hint leaking in: never invent a wake word
    return whisper_text
