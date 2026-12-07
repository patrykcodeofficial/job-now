import math


def round_half_up(value: float, decimals: int = 0) -> float:
    """JavaScript's Math.round: halves go up (0.125 -> 0.13). Python's round() sends them to the even digit."""
    factor = 10.0**decimals
    return math.floor(value * factor + 0.5) / factor
