"""The rows of a tab-separated table, and the faults that the input tables
share."""

from collections import defaultdict

from .controls import quoted_if_needed


def row_fields(lines: list[str], header: bool = True) -> dict[int, list[str]]:
    """Return the fields of each row of a table.

    Parameters
    ----------
    lines
        The lines of the table, the header line first when it has one.
    header
        Whether line 1 is a header line.

    Returns
    -------
    dict
        The fields by line number. An empty line is no row.
    """
    first = 2 if header else 1
    return {
        number: line.split('\t')
        for number, line in enumerate(lines[first - 1 :], start=first)
            if line
    }  # fmt: skip


def header_fault(file: str, lines: list[str], columns: tuple[str, ...]) -> str:
    """Return the stop text of a table without a column name in line 1.

    Parameters
    ----------
    file
        The word that names the file, such as `streams`.
    lines
        The lines of the table, the header line first.
    columns
        The columns that the header line needs.

    Returns
    -------
    str
        The stop text, empty when line 1 names a column.
    """
    if ''.join(lines[:1]).strip('\t'):
        return ''
    return (
        f'line 1 of the {file} file is empty; give it the columns: '
        + ', '.join(columns)
    )


def double_path_fault(
    file: str, paths: dict[int, str], cut: int | None = None
) -> str:
    """Return the stop text of the first path that more than 1 row names.

    Parameters
    ----------
    file
        The word that names the file, such as `streams`.
    paths
        The path of each row, by line number.
    cut
        The most characters of the path in the stop text, or None for each
        one.

    Returns
    -------
    str
        The stop text with the first 2 lines of the path, empty when each
        path has 1 row.
    """
    numbers = defaultdict(list)
    for number, path in paths.items():
        numbers[path].append(number)
    for path, (first, *others) in numbers.items():
        if others:
            return (
                f'the {file} file names a path twice: '
                f'{quoted_if_needed(path, cut)}; keep 1 of line {first} and '
                f'line {others[0]}'
            )
    return ''
