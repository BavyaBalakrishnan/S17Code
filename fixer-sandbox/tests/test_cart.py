from src.cart import add_item, total


def test_add_to_an_existing_cart():
    cart = ["apple"]
    assert add_item("pear", cart) == ["apple", "pear"]


def test_each_new_cart_starts_empty():
    # Two shoppers who never passed a cart must not share one.
    assert add_item("apple") == ["apple"]
    assert add_item("pear") == ["pear"]


def test_total():
    assert total([1.10, 2.20]) == 3.30
