from pricing import format_price


def checkout_label(cents: int) -> str:
    return format_price(cents)