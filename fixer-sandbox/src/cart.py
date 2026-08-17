"""Shopping cart helpers."""


def add_item(item, items=[]):
    """Add an item to a cart and return the cart."""
    items.append(item)
    return items


def total(prices):
    """Sum a list of prices, rounded to cents."""
    return round(sum(prices), 2)
