"""Small numeric helpers."""


def average(numbers):
    """Arithmetic mean of a sequence of numbers."""
    return sum(numbers) / len(numbers)


def percentage(part, whole):
    """What percentage `part` is of `whole`."""
    return (part / whole) * 100


def clamp(value, low, high):
    """Constrain value to the range [low, high]."""
    return max(low, min(high, value))
