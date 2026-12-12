"""The records of the read commands: lines of tab-separated fields.

A record starts with its head word, and each other field is `key=value`.
"""

from typing import Any

from video_library.controls import escaped


def record(head: str, /, **values: Any) -> str:
    """Return the record `head` with its fields joined by tabs.

    Parameters
    ----------
    head
        The head word, such as `title`.
    values
        The value of each field, in field order.

    Returns
    -------
    str
        The fields that `record_fields` gives, joined by tabs.
    """
    return '\t'.join(record_fields(head, **values))


def record_fields(head: str, /, **values: Any) -> list[str]:
    """Return the fields of the record `head`.

    Parameters
    ----------
    head
        The head word, such as `title`.
    values
        The value of each field, in field order.

    Returns
    -------
    list[str]
        The word `head`, then a `key=value` field of each item of `values`
        that holds a value, in the order of `values`.
    """
    pairs = [
        f'{key}={value}'
        for key, value in values.items()
            if value is not None
    ]  # fmt: skip
    return [head, *pairs]


def print_record(line: str) -> None:
    """Print one line of tab-separated fields as it comes.

    Parameters
    ----------
    line
        The fields, joined by tabs, that `print_fields` prints.
    """
    print_fields(line.split('\t'))


def print_fields(fields: list[str]) -> None:
    """Print the fields of one record as it comes, joined by tabs.

    Parameters
    ----------
    fields
        The fields. Each prints in the form that `escaped` gives after a
        double of each backslash, so that a backslash of the text reads
        apart from an escape.
    """
    shown = [escaped(field.replace('\\', '\\\\')) for field in fields]
    print('\t'.join(shown), flush=True)
