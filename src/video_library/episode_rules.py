"""The rule of an episode video: its title, the count of its episodes and
its 3D label. The label functions read the name of a film too."""

import re

from .catalog_text import key_lines
from .library import count_3d_parts, is_3d_label, label_3d
from .names import slug

# The stem of a library name of an episode with words after its code, which
# group 1 holds.
_LIBRARY_STEM = re.compile(
    r'[a-z0-9.-]+?\.s[0-9]+e[0-9]+(?:-?e[0-9]+)*\.([a-z0-9.-]+)'
)


def label_key(label: str) -> str:
    """Return the line of the key `label`, or '' for an empty label."""
    return key_lines({'label': label}) if label else ''


def label_beside(path: str, titles: tuple[str, ...]) -> str:
    """Return the 3D label of the name of the file `path`. A word of a
    title of `titles` is no word of a label (`untitled`)."""
    return label_3d(untitled(path, titles))


def untitled(path: str, titles: tuple[str, ...]) -> str:
    """Return the words of the name of the file `path`, joined by dots, with
    the word `x` in place of each title of `titles` (`_without_title`)."""
    name = re.sub(r'[\[\](){},;]', ' ', path.rpartition('/')[2])
    words = slug(name).replace('-', '.')
    for title in filter(None, map(slug, titles)):
        words = _without_title(words, title.replace('-', '.'))
    return words


def _without_title(words: str, title: str) -> str:
    """Return `words` with the word `x` in place of the first copy of the
    words `title`, or, without a copy, of each layout word of `title`. Such a
    word gives no label by itself."""
    copy = rf'(?<![^.]){re.escape(title)}(?![^.])'
    if re.search(copy, words):
        return re.sub(copy, 'x', words, count=1)
    layouts = {word for word in title.split('.') if label_3d(f'3d.{word}')}
    return '.'.join(
        'x' if word in layouts else word for word in words.split('.')
    )


def library_words(path: str) -> str:
    """Return the words after the episode code of the name of the video
    `path`, or '' for a name that is no library name (`_LIBRARY_STEM`)."""
    stem = path.rpartition('/')[2].rpartition('.')[0]
    found = _LIBRARY_STEM.fullmatch(stem)
    return found[1] if found else ''


def hand_keys(words: str) -> tuple[str, str]:
    """Return the title and the label that a rule by hand gives for the
    `words` of a library name, or 2 empty texts. `plan` takes no 3D label
    without a title, and no title that starts with `3d`."""
    if words.startswith('3d'):
        return '', ''
    if count_3d_parts(words) != 1 or not is_3d_label(f'.{words}'):
        return '', ''
    title = '.'.join(words.split('.')[:-2])
    return (title, label_3d(words)) if title else ('', '')
