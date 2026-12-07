import math
import re
from typing import Final

JS_DECIMAL_RE: Final = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")
JS_PREFIXED_RE: Final = re.compile(r"0([xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)")
JS_INFINITY_RE: Final = re.compile(r"[+-]?Infinity")


def round_half_up(value: float, decimals: int = 0) -> float:
    """JavaScript's Math.round: halves go up (0.125 -> 0.13). Python's round() sends them to the even digit."""
    factor = 10.0**decimals
    return math.floor(value * factor + 0.5) / factor


def js_number_from_text(text: str) -> float:
    """JavaScript's Number(text), so text settings and headers read the same as in the Node version:
    spaces around are ignored, "" is 0, "0x10" is 16, "1e3" is 1000; text that is not a number is NaN
    (Python's float() would also take "1_0", "inf" or "nan")."""
    text = text.strip()
    if not text:
        return 0.0
    if JS_PREFIXED_RE.fullmatch(text):
        return float(int(text, 0))
    if JS_DECIMAL_RE.fullmatch(text):
        return float(text)
    if JS_INFINITY_RE.fullmatch(text):
        return -math.inf if text.startswith("-") else math.inf
    return math.nan
