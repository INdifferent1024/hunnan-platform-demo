import re


INDUSTRY_RELATIONS: dict[tuple[str, str], float] = {
    ("IND-ZZ", "IND-XX"): 0.5,
    ("IND-XX", "IND-ZZ"): 0.5,
    ("IND-ZZ", "IND-XC"): 0.3,
    ("IND-XC", "IND-ZZ"): 0.3,
    ("IND-ZZ", "IND-JN"): 0.3,
    ("IND-JN", "IND-ZZ"): 0.3,
}


def text_bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"[\s\W_]+", "", (text or "").lower(), flags=re.UNICODE)
    return {cleaned[index : index + 2] for index in range(len(cleaned) - 1)}
