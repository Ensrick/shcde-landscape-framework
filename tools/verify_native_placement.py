"""Execute audited native acceptance kernels in an isolated emulator.

Never loads a game process or patches the installation. Test inputs are synthetic
memory; actual conditional branches/stores come from the player's local DLL.
Footprint iteration, rendering, Steam, concurrency and hook trampolines are not
emulated. This is not in-game acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import re

import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDX,
    UC_X86_REG_RSI, UC_X86_REG_RDI, UC_X86_REG_RBP, UC_X86_REG_RSP, UC_X86_REG_R8,
    UC_X86_REG_R9, UC_X86_REG_R12, UC_X86_REG_R13, UC_X86_REG_R14, UC_X86_REG_R15, UC_X86_REG_RIP)

HASH = "fbcb93195fc7efca9bdac5204852efdd76f9818f59a6711750d77c9cef2831e2"


def spawn_slots(image, data):
    """Verify allocator return values against actual native field writes."""
    machine = Uc(UC_ARCH_X86, UC_MODE_64)
    base = image.OPTIONAL_HEADER.ImageBase
    machine.mem_map(base, (image.OPTIONAL_HEADER.SizeOfImage + 4095) // 4096 * 4096)
    for section in image.sections:
        if section.SizeOfRawData:
            start = section.PointerToRawData
            machine.mem_write(base + section.VirtualAddress, data[start:start + section.SizeOfRawData])
    manager, stack, stop = 0x300000000, 0x400000000, 0x500000000
    machine.mem_map(manager, 0xa0000); machine.mem_map(stack, 0x2000); machine.mem_map(stop, 0x1000)
    def boundary(cpu, address, length, unused):
        # This visual-setup call occurs after allocation and every asserted field
        # write. Its process function pointer is unavailable in an emulator.
        if address == base + 0x1076e7:
            cpu.reg_write(UC_X86_REG_RIP, base + 0x1076ef)
    machine.hook_add(UC_HOOK_CODE, boundary)
    results = []
    for slot in (1, 7, 3999):
        machine.mem_write(manager, bytes(0xa0000))
        for occupied in range(1, slot):
            machine.mem_write(manager + 24 + occupied * 156 + 0x50, struct.pack("<H", 1))
        x, y, kind, global_id = 127, 143, 2, 12345
        machine.mem_write(base + 0x402ff2c + y * 12, struct.pack("<I", y * 800))
        machine.mem_write(base + 0x3665f84, struct.pack("<I", global_id))
        rsp = stack + 0x1808
        machine.mem_write(rsp, struct.pack("<Q", stop))
        for offset, value in ((0x28, 1), (0x30, 0), (0x38, 0), (0x40, 3)):
            machine.mem_write(rsp + offset, struct.pack("<Q", value))
        for register, value in ((UC_X86_REG_RCX, manager), (UC_X86_REG_RDX, x), (UC_X86_REG_R8, y),
                                (UC_X86_REG_R9, kind), (UC_X86_REG_RSP, rsp)):
            machine.reg_write(register, value)
        machine.emu_start(base + 0x107390, stop, count=100000)
        returned = machine.reg_read(UC_X86_REG_RAX)
        assert returned == slot, (slot, returned)
        written = bytes(machine.mem_read(manager + 24 + returned * 156, 156))
        actual = (struct.unpack_from("<H", written, 0x6e)[0], struct.unpack_from("<H", written, 0x70)[0],
                  struct.unpack_from("<H", written, 0x52)[0], struct.unpack_from("<I", written, 0x58)[0])
        assert actual == (x, y, kind, global_id), actual
        preceding = machine.mem_read(manager + 24 + (returned - 1) * 156 + 0x6e, 4)
        assert struct.unpack("<HH", preceding) != (x, y), "One-based accessor unexpectedly matched native slot"
        results.append({"native_slot": returned, "coordinates": [x, y], "kind": kind, "global_id": global_id,
                        "preceding_slot_does_not_match": True})
    return results


def check(native, output):
    data = native.read_bytes()
    if hashlib.sha256(data).hexdigest() != HASH:
        raise ValueError("Only the audited native build is supported")
    image = pefile.PE(data=data)
    source = (Path(__file__).resolve().parents[1] / "src/LandscapeFramework.Game/AcceptedTerrainHook.cs").read_text(encoding="utf-8")
    for label, rva in (("Surface", 0x7082e), ("Clear", 0x7aff0)):
        declaration = re.search(label + r"Bytes = \{([^}]+)", source)
        expected = bytes(int(value, 16) for value in re.findall(r"0x([0-9a-f]+)", declaration[1]))
        offset = image.get_offset_from_rva(rva)
        assert data[offset:offset + len(expected)] == expected, label + " production guard does not match the game"
    base = image.OPTIONAL_HEADER.ImageBase
    cpu = Uc(UC_ARCH_X86, UC_MODE_64)
    for rva, length in ((0x70000, 0x1000), (0x7a000, 0x2000), (0x4ddd000, 0x1000),
                        (0xd9000, 0x1000), (0x64000, 0x1000), (0x61000, 0x1000)):
        cpu.mem_map(base + rva, length)
        if rva in (0x70000, 0x7a000):
            offset = image.get_offset_from_rva(rva)
            cpu.mem_write(base + rva, data[offset:offset + length])
    # External update/random/resource helpers are inert. The kernels' rejection
    # tests and writes, including unchanged-type stores, execute real instructions.
    for helper in (0xd90d0, 0x64a50, 0x61ed0):
        cpu.mem_write(base + helper, b"\xc3")
    manager, stack = 0x300000000, 0x400000000
    cpu.mem_map(manager, 0x2050000); cpu.mem_map(stack, 0x2000)
    tile, y = 123, 300
    observed = []
    def instruction(machine, address, size, unused):
        if address in (base + 0x70952, base + 0x7b007):
            machine.emu_stop()
        elif address == base + 0x7082e:
            observed.append((machine.reg_read(UC_X86_REG_RBP), machine.reg_read(UC_X86_REG_R12), "surface"))
        elif address == base + 0x7aff0:
            row = machine.reg_read(UC_X86_REG_RDX)
            observed.append((machine.reg_read(UC_X86_REG_RBP), row, "earth"))
    cpu.hook_add(UC_HOOK_CODE, instruction)
    results = []
    def run(name, kind=1, flags=0x8000, unit=0, tree=0, accepted=True, earth=False, previous=0):
        observed.clear()
        for register in (UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                         UC_X86_REG_RSI, UC_X86_REG_RDI, UC_X86_REG_RBP, UC_X86_REG_R8,
                         UC_X86_REG_R9, UC_X86_REG_R12, UC_X86_REG_R13, UC_X86_REG_R14, UC_X86_REG_R15):
            cpu.reg_write(register, 0)
        rsp = stack + 0x800
        for register, value in ((UC_X86_REG_RDI, manager), (UC_X86_REG_RSP, rsp), (UC_X86_REG_RBP, tile),
                                (UC_X86_REG_R12, y), (UC_X86_REG_R13, base if earth else 0), (UC_X86_REG_R15, kind)):
            cpu.reg_write(register, value)
        cpu.mem_write(rsp + 0x88, struct.pack("<I", tile)); cpu.mem_write(rsp + 0x90, struct.pack("<I", y))
        cpu.mem_write(rsp + 0xc8, b"\0")
        for offset, value in ((0x898400 + tile * 4, struct.pack("<I", flags)),
                              (0xb0bca0 + tile * 2, struct.pack("<H", unit)),
                              (0xa6f260 + tile * 2, struct.pack("<H", tree)),
                              (0x9d2500 + tile, bytes([previous])),
                              (0xd7e5a0 + tile, b"\x08"), (0xdccac0 + tile, b"\x08"), (0x204e818, b"\0")):
            cpu.mem_write(manager + offset, value)
        cpu.emu_start(base + (0x7aedf if earth else 0x70105), base + 0x7b060, count=3000)
        assert bool(observed) == accepted, (name, observed)
        assert all((a, b) == (tile, y) for a, b, _ in observed), (name, observed)
        stored = cpu.mem_read(manager + 0x9d2500 + tile, 1)[0]
        if accepted:
            assert stored == (0 if earth else kind), (name, stored)
        else:
            assert stored == previous, (name, "rejected cell changed")
        results.append({"case": name, "accepted": accepted, "observed": list(observed), "stored_type": stored})
    for kind in (1, 2, 16, 32, 64, 128):
        run("accepted surface " + str(kind), kind)
        run("same-type repaint " + str(kind), kind, previous=kind)
    for name, flags in (("building", 0x8400), ("wall", 0x8100), ("sea", 1), ("edge", 0x10)):
        run("rejected " + name, flags=flags, accepted=False)
    run("rejected unit", unit=5, accepted=False)
    run("rejected vegetation", tree=5, accepted=False)
    run("earth accepted", kind=0, earth=True, previous=16)
    run("earth rejected tree", kind=0, flags=0x9000, earth=True, accepted=False, previous=16)
    run("earth rejected wall", kind=0, flags=0x8100, earth=True, accepted=False, previous=16)
    slots = spawn_slots(image, data)
    with output.open("x", encoding="utf-8") as stream:
        json.dump({"native_sha256": HASH, "cases": results, "spawn_slots": slots,
                   "scope": "isolated native kernels and allocation; external visual callback skipped; not an in-game test"}, stream, indent=2)
    print(f"Native acceptance kernels passed: {len(results)} cell cases, {len(slots)} allocator slot cases.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    check(args.native, args.out)
