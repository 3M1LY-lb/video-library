"""The calls of the Linux kernel on its keys, `add_key`, `request_key` and
`keyctl`, and a seccomp filter that refuses them.
"""

from collections.abc import Iterator
from errno import ENOSYS
from itertools import starmap
from struct import calcsize, pack
from typing import NamedTuple

# The values of the architecture of a call, from linux/audit.h.
_X86_64 = 0xC000003E
_I386 = 0x40000003
_AARCH64 = 0xC00000B7
_ARM = 0x40000028
# The bit of an x32 call, from asm/unistd.h of x86.
_X32 = 0x40000000
# The codes of 3 BPF instructions, from linux/bpf_common.h: load a word of
# the call, jump on an equal value, and return.
_LOAD = 0x20
_EQUAL = 0x15
_RETURN = 0x06
# The code, the 2 jumps and the value of an instruction. Both machine types
# are little-endian.
_INSTRUCTION = '<HBBI'
# The places of 2 words in seccomp_data, and 2 results of a filter, from
# linux/seccomp.h.
_NUMBER = 0
_ARCHITECTURE = 4
_PERMIT = 0x7FFF0000
_REFUSE = 0x00050000 | ENOSYS


class KeyCalls(NamedTuple):
    """The key calls of 1 machine type.

    Parameters
    ----------
    keyctl
        The number of `keyctl` for a program of the machine type itself.
    numbers
        The numbers of the 3 calls by each architecture value that a call
        on this machine type can state.
    """

    keyctl: int
    numbers: dict[int, tuple[int, ...]]

    @property
    def filter(self) -> bytes:
        """The classic BPF program that `bwrap --seccomp` reads. Under it,
        the 3 calls and each call of another architecture fail with ENOSYS,
        and each other call passes."""
        return b''.join((
            _instruction(_LOAD, _ARCHITECTURE),
            *self._parts,
            _instruction(_RETURN, _REFUSE),
        ))  # fmt: skip

    @property
    def _parts(self) -> Iterator[bytes]:
        """The instructions for the calls of each architecture."""
        return starmap(_architecture_part, self.numbers.items())


def _architecture_part(architecture: int, numbers: tuple[int, ...]) -> bytes:
    """Return the instructions for a call of `architecture`. A call of
    another one jumps over them."""
    part = b''.join((
        _instruction(_LOAD, _NUMBER),
        *map(_refusal, numbers),
        _instruction(_RETURN, _PERMIT),
    ))  # fmt: skip
    length = len(part) // calcsize(_INSTRUCTION)
    return _instruction(_EQUAL, architecture, otherwise=length) + part


def _refusal(number: int) -> bytes:
    """Return the instructions that refuse the call `number`."""
    comparison = _instruction(_EQUAL, number, otherwise=1)
    return comparison + _instruction(_RETURN, _REFUSE)


def _instruction(code: int, value: int, otherwise: int = 0) -> bytes:
    """Return 1 instruction. When its comparison fails, the program jumps
    over the next `otherwise` instructions."""
    return pack(_INSTRUCTION, code, 0, otherwise, value)


# The key calls by the processor type and its bits. The numbers of x86_64
# and i386 are from asm/unistd_64.h and asm/unistd_32.h, those of aarch64
# from asm-generic/unistd.h, and those of ARM from arch/arm/tools/syscall.tbl
# of the kernel source.
KEY_CALLS = {
    ('x86_64', 64): KeyCalls(
        keyctl=250,
        numbers={
            _X86_64: (248, 249, 250, _X32 + 248, _X32 + 249, _X32 + 250),
            _I386: (286, 287, 288),
        },
    ),
    ('aarch64', 64): KeyCalls(
        keyctl=219,
        numbers={_AARCH64: (217, 218, 219), _ARM: (309, 310, 311)},
    ),
}
