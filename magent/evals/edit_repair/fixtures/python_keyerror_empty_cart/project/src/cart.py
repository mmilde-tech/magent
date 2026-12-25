def remove_last_item(cart: dict[str, int]) -> dict[str, int]:
    if not cart:
        return cart
    last_key = list(cart.keys())[-1]
    del cart[last_key]
    return cart


def item_count(cart: dict[str, int]) -> int:
    return cart["items"]  # KeyError when cart uses top-level keys, not nested "items"