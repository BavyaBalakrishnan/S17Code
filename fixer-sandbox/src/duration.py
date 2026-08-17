"""Parse human duration strings like '2h30m' into seconds."""
import re


def parse_duration(text):
    """Convert a duration string such as '2h30m' into a number of seconds."""
    match = re.match(r"(\d+)h(\d+)m", text)
    if not match:
        return 0
    hours, minutes = match.groups()
    return int(hours) * 3600 + int(minutes) * 60
