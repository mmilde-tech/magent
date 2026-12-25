def last_n_bars(values: list[int], n: int = 3) -> list[int]:
    # bug: returns one fewer point than requested
    return values[-(n - 1) :]