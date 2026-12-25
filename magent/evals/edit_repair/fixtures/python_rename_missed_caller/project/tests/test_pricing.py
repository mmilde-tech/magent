from pricing import format_cents


def test_format_cents():
    assert format_cents(199) == "$1.99"