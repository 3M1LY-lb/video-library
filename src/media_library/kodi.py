"""Kodi 21.3 name matching, replayed for the checks of a plan.

The expressions are the defaults of `xbmc/settings/AdvancedSettings.cpp`
at tag 21.3-Omega. The episode walk follows
`CVideoInfoScanner::EnumerateEpisodeItem`, and the title walk follows
`CUtil::CleanString`.
"""


def episodes(path: str) -> tuple[str, list[tuple[int, int, int]]]:
    """Return the episodes that Kodi reads from a TV show file path.

    Parameters
    ----------
    path
        The path of the file, with `/` between folders.

    Returns
    -------
    tuple
        The label of the first expression that matches, or an empty
        label, and each `(season, episode, sub-episode)` that Kodi adds.
        A match by date or by title adds no episode.
    """
    raise NotImplementedError


def clean_title(name: str) -> tuple[str, str]:
    """Return the title and the year that Kodi reads from a movie name.

    Parameters
    ----------
    name
        A file or folder name.

    Returns
    -------
    tuple
        The cleaned title and the year, or an empty year.
    """
    raise NotImplementedError
