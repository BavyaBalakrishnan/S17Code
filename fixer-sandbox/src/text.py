"""String helpers used across the app."""
import re


def slugify(text):
    """Turn a title into a URL-safe slug."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower())


def initials(name):
    """First letter of each word, uppercased."""
    return "".join(word[0].upper() for word in name.split())


def truncate(text, limit):
    """Shorten text to at most `limit` characters, ellipsis included."""
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"
