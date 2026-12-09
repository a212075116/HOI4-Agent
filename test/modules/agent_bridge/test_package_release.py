"""Tests for tools/package_release.py (PE x64 checks, binary path-leak gate, deterministic zip)."""

from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import package_release


def _make_fake_x64_dll(extra_payload: bytes = b"version.pdb\x00") -> bytes:
    buf = bytearray(0x200)
    buf[0:2] = b"MZ"
    e_lfanew = 0x80
    struct.pack_into("<I", buf, 0x3C, e_lfanew)
    buf[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<H", buf, e_lfanew + 4, 0x8664)  # AMD64
    struct.pack_into("<H", buf, e_lfanew + 22, 0x2002)  # IMAGE_FILE_DLL | EXECUTABLE_IMAGE
    return bytes(buf) + extra_payload


class TestPackageRelease(unittest.TestCase):
    def _seed_fake_repo(self, td: Path, *, with_root_license: bool = True, extra_ver: bytes = b"version.pdb\x00") -> tuple[Path, Path]:
        repo = td / "repo"
        hdr = repo / "src" / "plugin" / "adapter" / "agent_version.h"
        hdr.parent.mkdir(parents=True, exist_ok=True)
        hdr.write_text('#define AGENT_VERSION_1201 "' + ("a" * 64) + '"\n', encoding="ascii")
        mh = repo / "src" / "plugin" / "SDK_RVA" / "minihook" / "LICENSE.txt"
        mh.parent.mkdir(parents=True, exist_ok=True)
        mh.write_text("MinHook BSD-2-Clause License\n", encoding="utf-8")
        if with_root_license:
            (repo / "LICENSE").write_text("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n", encoding="utf-8")
        build_dir = repo / "build" / "Release"
        build_dir.mkdir(parents=True, exist_ok=True)
        (build_dir / "version.dll").write_bytes(_make_fake_x64_dll(extra_ver))
        (build_dir / "hoi4mcpagent.dll").write_bytes(_make_fake_x64_dll(b"hoi4mcpagent.pdb\x00"))
        return repo, build_dir

    def test_package_release_success_deterministic_and_notes(self):
        with tempfile.TemporaryDirectory() as td_raw:
            td = Path(td_raw).resolve()
            repo, build_dir = self._seed_fake_repo(td, with_root_license=True)
            out1 = td / "dist1"
            out2 = td / "dist2"
            notes = out1 / "RELEASE_NOTES.md"
            r1 = package_release.package_release("v0.1.0", out_dir=out1, build_dir=build_dir, repo_root=repo, notes_out=notes)
            r2 = package_release.package_release("v0.1.0", out_dir=out2, build_dir=build_dir, repo_root=repo)

            self.assertEqual(r1["zip_sha256"], r2["zip_sha256"])
            self.assertTrue(r1["root_license_included"])
            self.assertEqual(r1["hoi4_image_sha256"], "a" * 64)

            zp = Path(r1["zip_path"])
            with zipfile.ZipFile(zp, "r") as zf:
                self.assertEqual(
                    zf.namelist(),
                    [
                        "LICENSE",
                        "SHA256SUMS.txt",
                        "THIRD_PARTY_MINHOOK_LICENSE.txt",
                        "build/Release/hoi4mcpagent.dll",
                        "build/Release/version.dll",
                    ],
                )
            sums_txt = Path(r1["sums_path"]).read_text(encoding="utf-8")
            self.assertIn(r1["zip_sha256"], sums_txt)
            self.assertIn("build/Release/version.dll", sums_txt)
            self.assertIn("build/Release/hoi4mcpagent.dll", sums_txt)
            notes_txt = notes.read_text(encoding="utf-8")
            self.assertIn("HOI4 1.20.1.0", notes_txt)
            self.assertIn("a" * 64, notes_txt)
            self.assertIn("Windows Defender", notes_txt)

    def test_rejects_missing_root_license_unless_explicitly_allowed(self):
        with tempfile.TemporaryDirectory() as td_raw:
            td = Path(td_raw).resolve()
            repo, build_dir = self._seed_fake_repo(td, with_root_license=False)
            with self.assertRaises(FileNotFoundError):
                package_release.package_release("v0.1.0", out_dir=td / "dist", build_dir=build_dir, repo_root=repo)
            ok = package_release.package_release(
                "v0.1.0",
                out_dir=td / "dist",
                build_dir=build_dir,
                repo_root=repo,
                allow_missing_root_license=True,
            )
            self.assertFalse(ok["root_license_included"])

    def test_rejects_binary_path_and_pdb_leaks_and_non_x64_pe(self):
        with tempfile.TemporaryDirectory() as td_raw:
            td = Path(td_raw).resolve()
            # ASCII absolute PDB path leak
            repo1, bd1 = self._seed_fake_repo(td / "c1", extra_ver=rb"C:\dev\project\build\Release\version.pdb" + b"\x00")
            with self.assertRaises(RuntimeError) as ctx1:
                package_release.package_release("v0.1.0", out_dir=td / "d1", build_dir=bd1, repo_root=repo1)
            self.assertIn("BINARY_LEAK_DETECTED", str(ctx1.exception))

            # UTF-16LE drive path leak
            repo2, bd2 = self._seed_fake_repo(td / "c2", extra_ver="C:\\Users\\alice\\secret".encode("utf-16le") + b"\x00\x00")
            with self.assertRaises(RuntimeError) as ctx2:
                package_release.package_release("v0.1.0", out_dir=td / "d2", build_dir=bd2, repo_root=repo2)
            self.assertIn("BINARY_LEAK_DETECTED", str(ctx2.exception))

            # Non-PE file rejected
            repo3, bd3 = self._seed_fake_repo(td / "c3")
            (bd3 / "version.dll").write_bytes(b"NOT_A_DLL")
            with self.assertRaises(ValueError):
                package_release.package_release("v0.1.0", out_dir=td / "d3", build_dir=bd3, repo_root=repo3)

    def test_real_built_release_dlls_pass_zero_leak_check_when_present(self):
        bd = ROOT / "build" / "Release"
        if not ((bd / "version.dll").is_file() and (bd / "hoi4mcpagent.dll").is_file()):
            self.skipTest("build/Release DLLs not built in this workspace")
        for name in ("version.dll", "hoi4mcpagent.dll"):
            raw = package_release.verify_pe_x64_dll(bd / name)
            self.assertEqual(package_release.inspect_binary_path_leaks(raw, name), [])
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)


if __name__ == "__main__":
    unittest.main()
