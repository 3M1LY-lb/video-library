import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.steps import PreviewFile, RunStopped


class PreviewFileTests(TestCase):
    """Integration tests for video_library.steps.PreviewFile."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.preview = t.base / 'plan/preview'
        t.film = t.preview / 'Show X/film.x'
        for path, data in (
            (t.film, b'data'),
            (t.base / 'outside/film.x', b'outside'),
        ):
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
        t.preview_file = PreviewFile(t.preview, 'Show X/film.x')

    def test_data(t) -> None:
        with t.subTest('keeps the content of the first read'):
            ret = [t.preview_file.data]
            t.film.write_bytes(b'later')
            ret.append(t.preview_file.data)
            t.assertEqual(ret, [b'data', b'data'])

        with t.subTest('reads below a plan folder that is a link'):
            (t.base / 'link').symlink_to(t.base / 'plan')
            ret = PreviewFile(t.base / 'link/preview', 'Show X/film.x').data
            t.assertEqual(ret, b'later')

        with t.subTest('reads below a plan folder without read permission'):
            (t.base / 'plan').chmod(0o300)
            t.addCleanup((t.base / 'plan').chmod, 0o700)
            ret = PreviewFile(t.preview, 'Show X/film.x').data
            t.assertEqual(ret, b'later')

        file_text = 'a symbolic link; put the file itself in place of the link'
        folder_text = (
            'folder preview/{} is a symbolic link; put the folder itself in '
            'place of the link'
        )
        for name, link, target, reason in (
            ('a file outside the folder', 'A/film.x',
             t.base / 'outside/film.x', file_text),
            ('a file inside the folder', 'B/film.x', t.film, file_text),
            ('a folder outside the folder', 'C', t.base / 'outside',
             folder_text.format('C')),
            ('a folder inside the folder', 'D', t.film.parent,
             folder_text.format('D')),
        ):  # fmt: skip
            with t.subTest(f'refuses a link to {name}'):
                path = f'{link[0]}/film.x'
                (t.preview / link).parent.mkdir(exist_ok=True)
                (t.preview / link).symlink_to(target)

                with t.assertRaises(RunStopped) as caught:
                    _ = PreviewFile(t.preview, path).data

                t.assertEqual(
                    str(caught.exception),
                    f'bad preview file {t.preview / path}: {reason}',
                )

    def test_refusal(t) -> None:
        with t.subTest('refuses a file 1 byte over the limit'):
            os.truncate(t.film, 33554433)
            ret = t.preview_file.refusal
            t.assertEqual(
                ret,
                'preview file over 33554432 bytes: Show X/film.x; run plan '
                'again; for a README.md, first give 1 or more of its notes a '
                "rule with action = 'remove'",
            )

        with t.subTest('passes a file of the most bytes'):
            os.truncate(t.film, 33554432)
            ret = t.preview_file.refusal
            t.assertEqual(ret, '')

    def test_is_there(t) -> None:
        t.film.unlink()
        with t.subTest('a missing file'):
            ret = t.preview_file.is_there
            t.assertIs(ret, False)

        with t.subTest('a folder in place of the file'):
            t.film.mkdir()
            ret = t.preview_file.is_there
            t.assertIs(ret, False)

        with t.subTest('a file in place of the folder'):
            t.film.rmdir()
            t.film.parent.rmdir()
            t.film.parent.write_bytes(b'file')
            ret = t.preview_file.is_there
            t.assertIs(ret, False)
