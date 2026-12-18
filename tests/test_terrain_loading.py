"""Compare the owned Gold HD tile-copy path and its original selector on borrowed data."""
import hashlib
import os
from pathlib import Path
import struct

import pytest

pefile = pytest.importorskip('pefile')
unicorn = pytest.importorskip('unicorn')
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP


@pytest.fixture(scope='module')
def image():
    if not os.environ.get('MAJESTY_GAME_SOURCE'):
        pytest.skip('Requires the owned Gold HD executable')
    raw = (Path(os.environ['MAJESTY_GAME_SOURCE']) / 'MajestyHD - Old.exe').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '654365fd1bdefa6d7f2349d162869f255388fadcb1bb8db9f7db2f3468dd5542'
    return pefile.PE(data=raw).get_memory_mapped_image()


def test_loading_call_sites(image):
    # Only these return addresses qualify for the direct-call overrides.
    for after, target in [(0x004e68ea, 0x0064b366), (0x004e6a78, 0x0064b2fa),
                          (0x004ef714, 0x0064b45f), (0x004ef8a5, 0x0064b45f),
                          (0x004ef9a5, 0x0064b45f), (0x004d9824, 0x004f6080),
                          (0x0064dfc6, 0x00656b16), (0x00614e8b, 0x0060ec30),
                          (0x00614ea7, 0x00601880), (0x00614eae, 0x00614f80),
                          (0x00614fbd, 0x00602320)]:
        offset = after - 0x400000
        assert image[offset-5:offset] == struct.pack('<Bi', 0xe8, target-after), hex(after)


@pytest.mark.parametrize('weights', [(0,), (1,), (0, 1, 0), (4, 0, 8), (1, 2, 3, 4, 5)])
def test_copy_elision_keeps_tile_ids_rng_and_source(image, weights):
    cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    cpu.mem_map(0, 4096)  # FS exception chain
    cpu.mem_map(0x400000, (len(image) + 4095) & ~4095)
    cpu.mem_write(0x400000, image)
    stack, table, entries, heap = 0x2004000, 0x2005000, 0x2005100, 0x2006000
    cpu.mem_map(0x2000000, 0x10000)

    def write(addr, *args):
        cpu.mem_write(addr, struct.pack(f'<{len(args)}I', *args))

    def read(addr):
        return struct.unpack('<I', cpu.mem_read(addr, 4))[0]

    write(0x71fc78, 1)  # RNG already initialized by the outer generator
    write(table, 0x68bc64)
    write(table + 16, table + 64, 3, 3, table + 68, 3, 3)
    cpu.mem_write(table + 64, b'one\0two\0')
    end = entries + 28 * len(weights)
    write(table + 44, entries, end, end)
    for i, weight in enumerate(weights):
        write(entries + 28*i, 0x68bc94, 1000+i, weight, 91, 92, 93, 94)
    original = bytes(cpu.mem_read(table, end-table))
    live = set()
    allocations = 0

    def allocator(c, pc, size, context):
        nonlocal allocations
        sp = c.reg_read(UC_X86_REG_ESP)
        arg = read(sp + 4)
        if pc == 0x64d4b6:
            if arg:
                live.remove(arg)
        else:
            assert arg <= 256 and allocations < 16
            addr = heap + allocations * 256
            allocations += 1
            live.add(addr)
            c.reg_write(UC_X86_REG_EAX, addr)
        c.reg_write(UC_X86_REG_ESP, sp + 4)
        c.reg_write(UC_X86_REG_EIP, read(sp))

    # Only replace CRT allocation and free. Execute the actual string and
    # vector constructors and destructors in the original path, and the actual
    # weighted choice and RNG in both runs.
    for addr in (0x64c616, 0x64d59f, 0x64d4b6):
        cpu.hook_add(unicorn.UC_HOOK_CODE, allocator, begin=addr, end=addr)
    for seed in (0, 1, 42, 494276409, 1589138072, 0xffffffff):
        allocations = 0
        write(0x71fc74, seed)
        write(stack, 17, 19)
        cpu.reg_write(UC_X86_REG_ESP, stack)
        cpu.reg_write(UC_X86_REG_EAX, table)
        cpu.emu_start(0x614e95, 0x614eae, timeout=100000, count=10000)
        assert cpu.reg_read(UC_X86_REG_EIP) == 0x614eae
        assert cpu.reg_read(UC_X86_REG_ESP) == stack + 8
        assert allocations == 6 and not live
        expected = (cpu.reg_read(UC_X86_REG_EAX), read(0x71fc74))
        assert bytes(cpu.mem_read(table, end-table)) == original

        write(0x71fc74, seed)
        write(stack, 0x200f000)
        cpu.reg_write(UC_X86_REG_ESP, stack)
        cpu.reg_write(UC_X86_REG_ECX, table)
        cpu.emu_start(0x602320, 0x200f000, timeout=100000, count=10000)
        assert cpu.reg_read(UC_X86_REG_EIP) == 0x200f000
        assert cpu.reg_read(UC_X86_REG_ESP) == stack + 4
        assert (read(cpu.reg_read(UC_X86_REG_EAX)+4), read(0x71fc74)) == expected
        assert bytes(cpu.mem_read(table, end-table)) == original
        assert allocations == 6 and not live
