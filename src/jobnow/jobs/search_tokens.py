import re
import unicodedata

# Letters/digits plus the characters that matter in tech names: c++, c#, node.js, .net.
# [^\W_] = a Unicode letter or digit (\w without the underscore).
TOKEN_RE = re.compile(r"(?:[^\W_]|[+#.])+")
HAS_ALNUM_RE = re.compile(r"[^\W_]")


def normalize_text(text: str) -> str:
    """Lowercase without Polish diacritics: "Łódź" -> "lodz"."""
    decomposed = unicodedata.normalize("NFD", text.lower().replace("ł", "l"))
    return "".join(c for c in decomposed if not unicodedata.category(c).startswith("M"))


def to_search_tokens(*texts: str) -> list[str]:
    """Whole-word search tokens, so "java" does not match "javascript".

    Dotted names also yield their parts: "node.js" -> "node.js", "node", "js".
    """
    tokens: dict[str, None] = {}  # insertion-ordered set

    def add(token: str) -> None:
        if HAS_ALNUM_RE.search(token):
            tokens[token] = None

    for text in texts:
        for match in TOKEN_RE.finditer(normalize_text(text)):
            token = match.group().lstrip("+#").rstrip(".")  # "#hiring" -> "hiring", "react." -> "react"
            add(token)
            if "." in token:
                for part in token.split("."):
                    add(part)
    return list(tokens)
