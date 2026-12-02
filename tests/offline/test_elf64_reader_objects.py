#!/usr/bin/env python3
"""Exercise the ELF reader with a compiled object, without NVIDIA binaries or GPUs."""
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Elf64ReaderObjectsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The fixture checks the x86-64 ELF ABI used by the reference RM object,
        # including R_X86_64_64. Other hosts can still run the extractor tests.
        if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
            raise unittest.SkipTest("compiled ELF fixture requires Linux x86-64")
        cc = shutil.which("cc")
        cls.readelf = shutil.which("readelf")
        if cc is None or cls.readelf is None:
            raise unittest.SkipTest("compiled ELF fixture requires cc and readelf")
        spec = importlib.util.spec_from_file_location("elf64_reader_objects", ROOT / "tools/_elf64_reader.py")
        cls.reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.reader)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name)
        source = cls.path / "fixture.c"
        source.write_text(
            "int initialized = 7;\n"
            "int uninitialized[4];\n"
            "int answer(void) { return initialized; }\n"
            "int *reference = &initialized;\n",
            encoding="utf-8",
        )
        obj = cls.path / "fixture.o"
        subprocess.run(
            [cc, "-c", "-O0", "-fno-common", "-fno-pic", "-fno-pie", "-o", str(obj), str(source)],
            check=True, capture_output=True, text=True,
        )
        cls.raw = obj.read_bytes()

    def check_object(self, raw, name):
        path = self.path / name
        path.write_bytes(raw)
        # Binutils validates the generated ELF variants independently of our reader.
        check = subprocess.run(
            [self.readelf, "-h", "-S", "-s", "-r", "-W", str(path)],
            capture_output=True, text=True, check=True, env={**os.environ, "LC_ALL": "C"},
        )
        self.assertEqual(check.stderr, "")
        elf = self.reader.Elf64Relocatable.from_path(path)
        symbols = elf.symbols()
        by_name = {x["name"]: x for x in symbols}
        self.assertEqual(by_name["answer"]["st_type"], 2)  # STT_FUNC
        self.assertEqual(by_name["initialized"]["st_type"], 1)  # STT_OBJECT
        self.assertEqual(by_name["uninitialized"]["st_size"], 16)
        self.assertEqual(elf.section_name(by_name["uninitialized"]["st_shndx"]), ".bss")
        self.assertEqual(elf.section_data(".bss"), b"")
        value = by_name["initialized"]
        data = elf.section_data(value["st_shndx"])
        self.assertEqual(struct.unpack_from("<i", data, value["st_value"])[0], 7)
        pointer = by_name["reference"]
        relocations = [
            r for sec in elf.sections
            if sec["sh_type"] == 4 and sec["sh_info"] == pointer["st_shndx"]  # SHT_RELA
            for r in elf.relocations(sec["name"])
        ]
        self.assertEqual(len(relocations), 1)
        offset, symbol, kind, addend = relocations[0]
        self.assertEqual(
            (offset, symbols[symbol]["name"], kind, addend),
            (pointer["st_value"], "initialized", 1, 0),  # R_X86_64_64
        )
        return by_name

    def test_compiled_sections_symbols_and_relocations(self):
        self.check_object(self.raw, "ordinary.o")

    def test_extended_section_numbering(self):
        raw = bytearray(self.raw)
        shoff, = struct.unpack_from("<Q", raw, 40)
        count, names = struct.unpack_from("<HH", raw, 60)
        # Move e_shnum/e_shstrndx into the escape fields of section header zero.
        struct.pack_into("<HH", raw, 60, 0, 0xffff)
        struct.pack_into("<Q", raw, shoff + 32, count)
        struct.pack_into("<I", raw, shoff + 40, names)
        self.check_object(raw, "extended-sections.o")

    def test_extended_symbol_section_index(self):
        raw = bytearray(self.raw)
        elf = self.reader.Elf64Relocatable(raw)
        sym_idx = elf.section_index(".symtab")
        symtab = elf.sections[sym_idx]
        symbols = elf.symbols()
        target = next(i for i, x in enumerate(symbols) if x["name"] == "initialized")
        index = symbols[target]["st_shndx"]
        extended = [0] * len(symbols)
        extended[target] = index
        # Use SHN_XINDEX for the data symbol, with its real index in a linked
        # SHT_SYMTAB_SHNDX section. Keep the original section indices unchanged.
        struct.pack_into("<H", raw, symtab["sh_offset"] + target * symtab["sh_entsize"] + 6, 0xffff)
        shoff, = struct.unpack_from("<Q", raw, 40)
        stride, count = struct.unpack_from("<HH", raw, 58)
        headers = raw[shoff:shoff + stride * count]
        ext_offset = len(raw)
        raw.extend(struct.pack("<" + "I" * len(extended), *extended))
        raw.extend(b"\0" * (-len(raw) % 8))
        new_shoff = len(raw)
        raw.extend(headers)
        raw.extend(struct.pack(
            "<IIQQQQIIQQ", 0, 18, 0, 0, ext_offset,
            len(extended) * 4, sym_idx, 0, 4, 4,
        ))
        struct.pack_into("<Q", raw, 40, new_shoff)
        struct.pack_into("<H", raw, 60, count + 1)
        result = self.check_object(raw, "extended-symbol.o")
        self.assertEqual(result["initialized"]["st_shndx"], index)


if __name__ == "__main__":
    unittest.main()
