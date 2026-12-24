from unittest import TestCase

from video_library.key_calls import KEY_CALLS

# Each instruction is a code of 2 bytes, the 2 jumps of 1 byte, and a value
# of 4 bytes, all little-endian. The codes are 20 (load a word of the call),
# 15 (compare it) and 06 (return). 26000500 is the return of errno 38.
X86_64 = bytes.fromhex("""
    2000 00 00 04000000
    1500 00 0e 3e0000c0
    2000 00 00 00000000
    1500 00 01 f8000000  0600 00 00 26000500
    1500 00 01 f9000000  0600 00 00 26000500
    1500 00 01 fa000000  0600 00 00 26000500
    1500 00 01 f8000040  0600 00 00 26000500
    1500 00 01 f9000040  0600 00 00 26000500
    1500 00 01 fa000040  0600 00 00 26000500
    0600 00 00 0000ff7f
    1500 00 08 03000040
    2000 00 00 00000000
    1500 00 01 1e010000  0600 00 00 26000500
    1500 00 01 1f010000  0600 00 00 26000500
    1500 00 01 20010000  0600 00 00 26000500
    0600 00 00 0000ff7f
    0600 00 00 26000500
""")
AARCH64 = bytes.fromhex("""
    2000 00 00 04000000
    1500 00 08 b70000c0
    2000 00 00 00000000
    1500 00 01 d9000000  0600 00 00 26000500
    1500 00 01 da000000  0600 00 00 26000500
    1500 00 01 db000000  0600 00 00 26000500
    0600 00 00 0000ff7f
    1500 00 08 28000040
    2000 00 00 00000000
    1500 00 01 35010000  0600 00 00 26000500
    1500 00 01 36010000  0600 00 00 26000500
    1500 00 01 37010000  0600 00 00 26000500
    0600 00 00 0000ff7f
    0600 00 00 26000500
""")


class KeyCallsTests(TestCase):
    """Unit tests for video_library.key_calls.KeyCalls."""

    def test_keyctl(t) -> None:
        for machine, number in (('x86_64', 250), ('aarch64', 219)):
            with t.subTest(machine):
                ret = KEY_CALLS[machine, 64].keyctl
                t.assertEqual(ret, number)

    def test_filter(t) -> None:
        for machine, program in (('x86_64', X86_64), ('aarch64', AARCH64)):
            with t.subTest(machine):
                ret = KEY_CALLS[machine, 64].filter
                t.assertEqual(ret, program)
