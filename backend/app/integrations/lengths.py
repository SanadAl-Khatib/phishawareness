"""A text another system sends, held to its column's length (design call N3779).

Postgres refuses a text longer than its column, and the whole statement with it: one long display name stopped
a directory sync. SQLite keeps any length. One that only shows (a name, a department, a title) is cut; one
that names somebody or something (an address, a directory's id, GoPhish's rid or campaign number) never is,
for a cut one would name somebody else or nobody: that one record is left out, as one that holds a NUL is."""
from __future__ import annotations


def longest(column) -> int:
    """How many characters the model's column holds."""
    return column.type.length


def cut(text, column):
    """A text that only shows, as long as its column at the most; no text (None) as it is."""
    return text[:longest(column)] if isinstance(text, str) else text


def too_long(text, column) -> str | None:
    """What is wrong with an identifying text that its column cannot hold, in the words of a log line."""
    if isinstance(text, str) and len(text) > longest(column):
        return f"is longer than {longest(column)} characters"
    return None
