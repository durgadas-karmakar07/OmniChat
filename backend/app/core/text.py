"""Repairs texts that come from outside."""


def repair(text: str) -> str:
    """Repair the characters that the database refuses, or that can't be sent in a reply.

    One of them would lose the whole text. A copied text can contain the character NUL. An emoji
    can arrive in two halves, which are put together here. A half that stays alone becomes the
    sign for a broken character.
    """
    text = text.replace("\0", "")
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
