from src.text import initials, slugify, truncate


def test_slugify_simple():
    assert slugify("Hello World") == "hello-world"


def test_slugify_strips_trailing_punctuation():
    assert slugify("Hello World!") == "hello-world"


def test_slugify_strips_leading_punctuation():
    assert slugify("...Draft") == "draft"


def test_initials():
    assert initials("ada lovelace") == "AL"


def test_truncate_leaves_short_text_alone():
    assert truncate("short", 10) == "short"


def test_truncate_never_exceeds_the_limit():
    assert len(truncate("a" * 50, 10)) == 10
