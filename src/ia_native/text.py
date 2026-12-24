def is_safe_text(text: str) -> bool:
    return all(character in "\n\r\t" or character.isprintable() for character in text)
