from jobnow.jobs.search_tokens import normalize_text, to_search_tokens


def test_splits_into_lowercase_whole_words() -> None:
    assert to_search_tokens("Senior Java Developer (Spring)") == ["senior", "java", "developer", "spring"]


def test_keeps_tech_names_with_plus_hash_dot() -> None:
    assert to_search_tokens("C++ / C# / .NET") == ["c++", "c#", ".net", "net"]
    assert to_search_tokens("Node.js") == ["node.js", "node", "js"]


def test_splits_role_ids_and_drops_punctuation() -> None:
    assert to_search_tokens("frontend_developer", "React.", "#hiring") == ["frontend", "developer", "react", "hiring"]


def test_removes_polish_diacritics() -> None:
    assert to_search_tokens("Inżynier Łódź") == ["inzynier", "lodz"]
    assert normalize_text("ZAŻÓŁĆ GĘŚLĄ JAŹŃ") == "zazolc gesla jazn"


def test_dedupes_and_ignores_empty_input() -> None:
    assert to_search_tokens("React", "react", "") == ["react"]
    assert to_search_tokens("  !! ") == []
