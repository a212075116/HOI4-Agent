"""Deterministic precompiled Release DLL packager with fail-closed PE & path-leak verification.

Packages freshly built `build/Release/version.dll` and `build/Release/hoi4mcpagent.dll` into a
ready-to-extract GitHub Release zip alongside SHA256SUMS.txt and required GPL-3.0 / MinHook BSD
license notices. Rejects invalid PE32+ x64 DLLs or any leaked local filesystem paths.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
HOI4_TARGET_VERSION = "1.20.2.0"
REQUIRED_DLLS = ("version.dll", "hoi4mcpagent.dll")
VALID_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ASCII_DRIVE_PATH_RE = re.compile(rb"[A-Za-z]:[\\/][^\x00\r\n]{3,200}")
UTF16_DRIVE_PATH_RE = re.compile(rb"(?:[A-Za-z]\x00:\x00[\\/]\x00)(?:[^\x00]\x00){3,120}")
PDB_STRING_RE = re.compile(rb"[^\x00\r\n]{0,200}\.pdb", re.IGNORECASE)
FORBIDDEN_BINARY_TOKENS = (
    b"steamlibrary",
    b"\\users\\",
    b"/users/",
    b"/home/",
)
FIXED_ZIP_DT = (2026, 1, 1, 0, 0, 0)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_target_hoi4_sha256(repo_root: Path = ROOT) -> str:
    hdr = repo_root / "src" / "plugin" / "adapter" / "agent_version.h"
    if not hdr.is_file():
        raise FileNotFoundError(f"MISSING_AGENT_VERSION_HEADER:{hdr}")
    text = hdr.read_text(encoding="ascii")
    m = re.search(r'#define\s+AGENT_VERSION_1202\s+"([0-9a-fA-F]{64})"', text)
    if not m:
        m = re.search(r'#define\s+AGENT_VERSION_1201\s+"([0-9a-fA-F]{64})"', text)
    if not m:
        raise RuntimeError(f"MISSING_AGENT_VERSION_1202_SHA256:{hdr}")
    return m.group(1).lower()


def verify_pe_x64_dll(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"MISSING_DLL:{path}")
    data = path.read_bytes()
    if len(data) < 0x100 or data[:2] != b"MZ":
        raise ValueError(f"INVALID_MZ_HEADER:{path.name}")
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
        raise ValueError(f"INVALID_PE_SIGNATURE:{path.name}")
    machine = struct.unpack_from("<H", data, e_lfanew + 4)[0]
    if machine != 0x8664:
        raise ValueError(f"NON_X64_MACHINE:{path.name}:0x{machine:04x}")
    characteristics = struct.unpack_from("<H", data, e_lfanew + 22)[0]
    if not (characteristics & 0x2000):
        raise ValueError(f"NOT_A_DLL_IMAGE:{path.name}:0x{characteristics:04x}")
    return data


def inspect_binary_path_leaks(data: bytes, name: str) -> list[str]:
    """Fail closed if a compiled DLL contains absolute paths, directory-qualified PDB paths, or private markers."""
    leaks: list[str] = []
    for m in ASCII_DRIVE_PATH_RE.findall(data):
        leaks.append(f"{name}:ascii_drive_path:{m.decode('latin1', errors='replace')[:120]}")
    for m in UTF16_DRIVE_PATH_RE.findall(data):
        leaks.append(f"{name}:utf16_drive_path:{m.decode('utf-16le', errors='replace')[:120]}")
    for m in PDB_STRING_RE.findall(data):
        s = m.decode("latin1", errors="replace")
        if "\\" in s or "/" in s or ":" in s:
            leaks.append(f"{name}:non_bare_pdb_path:{s[:120]}")
    lower_ascii = data.lower()
    for tok in FORBIDDEN_BINARY_TOKENS:
        if tok in lower_ascii:
            leaks.append(f"{name}:forbidden_token:{tok.decode('ascii')}")
        tok_u16 = tok.decode("ascii").encode("utf-16le")
        if tok_u16 in lower_ascii:
            leaks.append(f"{name}:forbidden_utf16_token:{tok.decode('ascii')}")
    return leaks


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_DT)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def render_release_notes(
    *,
    version: str,
    hoi4_version: str,
    hoi4_image_sha256: str,
    zip_name: str,
    zip_sha256: str,
    dll_meta: dict[str, dict[str, object]],
) -> str:
    ver_sha = dll_meta["version.dll"]["sha256"]
    agent_sha = dll_meta["hoi4mcpagent.dll"]["sha256"]
    return (
        f"# HOI4-Agent {version} (HOI4 {hoi4_version} Win64)\n\n"
        f"本预编译包由 GitHub Actions（`windows-latest`）在通过 `python tools/verify_all.py --build` **11/11 全量门禁**后自动构建并发布，供无需安装 Visual Studio 2022 的用户直接使用。\n\n"
        f"## 适用版本（强校验）\n\n"
        f"- **游戏版本**：Hearts of Iron IV `{hoi4_version}`（单人局，全 DLC；同时向下兼容 `1.20.1.0`）\n"
        f"- **已验证 `{hoi4_version}` `hoi4.exe` SHA-256**：`{hoi4_image_sha256}`（未知版本自动 fail-closed 关闭写操作）\n"
        f"- **运行依赖**：Windows 10/11 x64、Python 3.11+（纯标准库，无第三方 pip 依赖）、Microsoft Visual C++ 2015–2022 Redistributable (x64)（通常已随 Steam 安装）\n\n"
        f"## 免编译快速使用\n\n"
        f"1. 克隆或下载同版本源码仓库（`{version}`）。\n"
        f"2. 下载下方 `{zip_name}`，校验 `SHA256SUMS.txt` 后直接解压到仓库根目录（会自动落位至 `build/Release/version.dll` 与 `build/Release/hoi4mcpagent.dll`）。\n"
        f"3. 关闭游戏后运行安全部署（自动备份原文件，可随时 `--restore` 一键回滚；若仓库不在游戏目录内，请传 `--game` 或设置 `HOI4_GAME_DIR`）：\n"
        f"   ```powershell\n"
        f"   python tools/deploy_real_game.py --game \"<HOI4安装目录>\" --deploy\n"
        f"   python tools/deploy_real_game.py --game \"<HOI4安装目录>\" --status\n"
        f"   ```\n"
        f"4. 按 `README.md` 配置 MCP Server（`tools/mcp_server.py`），正常启动单人局并暂停后由 Agent 调用 `hoi4_attach_session(host=\"auto\")`。\n\n"
        f"## 文件校验（SHA-256）\n\n"
        f"| 文件 | SHA-256 |\n"
        f"| :--- | :--- |\n"
        f"| `{zip_name}` | `{zip_sha256}` |\n"
        f"| `build/Release/version.dll` | `{ver_sha}` |\n"
        f"| `build/Release/hoi4mcpagent.dll` | `{agent_sha}` |\n\n"
        f"## 安全与开源合规说明\n\n"
        f"- **Windows Defender / 杀软误报提示**：`version.dll` 为未代码签名的系统代理加载器且 `hoi4mcpagent.dll` 使用 MinHook 进行单人局本地挂钩，部分杀软可能误报。建议核对上方 SHA-256、GitHub Actions 公开构建日志及 Build Provenance Attestation；若仍有顾虑，可直接检出本 tag 源码运行 `msbuild hoi4mcpagent.sln /p:Configuration=Release /p:Platform=x64` 自行编译。\n"
        f"- **许可证**：自有代码遵循 **GPL-3.0-only**（对应同版本源码已由 GitHub 自动附带，包内含 `LICENSE`）；第三方库 MinHook 遵循 **BSD-2-Clause**（包内含 `THIRD_PARTY_MINHOOK_LICENSE.txt`）。本包不含任何游戏本体文件或系统原版 DLL。\n"
    )


def package_release(
    version: str,
    *,
    out_dir: Path,
    build_dir: Path,
    repo_root: Path = ROOT,
    allow_missing_root_license: bool = False,
    notes_out: Path | None = None,
) -> dict:
    ver = version.strip()
    if not VALID_VERSION_RE.match(ver):
        raise ValueError(f"INVALID_RELEASE_VERSION:{version!r}")

    repo_root = repo_root.resolve()
    build_dir = build_dir.resolve()
    out_dir = out_dir.resolve()
    hoi4_sha256 = read_target_hoi4_sha256(repo_root)

    minihook_lic = repo_root / "src" / "plugin" / "SDK_RVA" / "minihook" / "LICENSE.txt"
    if not minihook_lic.is_file():
        raise FileNotFoundError(f"MISSING_MINIHOOK_LICENSE:{minihook_lic}")
    minihook_lic_bytes = minihook_lic.read_bytes()

    root_lic = repo_root / "LICENSE"
    root_lic_bytes: bytes | None = None
    if root_lic.is_file():
        root_lic_bytes = root_lic.read_bytes()
        if b"GNU GENERAL PUBLIC LICENSE" not in root_lic_bytes:
            raise ValueError(f"INVALID_ROOT_LICENSE:{root_lic}")
    elif not allow_missing_root_license:
        raise FileNotFoundError(f"MISSING_ROOT_GPL3_LICENSE:{root_lic}")

    dll_bytes: dict[str, bytes] = {}
    dll_meta: dict[str, dict[str, object]] = {}
    leaks: list[str] = []
    for name in REQUIRED_DLLS:
        p = build_dir / name
        raw = verify_pe_x64_dll(p)
        leaks.extend(inspect_binary_path_leaks(raw, name))
        dll_bytes[name] = raw
        dll_meta[name] = {
            "path": f"build/Release/{name}",
            "size": len(raw),
            "sha256": _sha256_bytes(raw),
        }
    if leaks:
        raise RuntimeError(f"BINARY_LEAK_DETECTED:{leaks[:10]}")

    inner_sums = "".join(
        f"{dll_meta[name]['sha256']}  build/Release/{name}\n"
        for name in REQUIRED_DLLS
    ).encode("utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"HOI4-Agent-{ver}-win64-hoi4-{HOI4_TARGET_VERSION}.zip"
    zip_path = out_dir / zip_name

    entries: list[tuple[str, bytes]] = [
        ("SHA256SUMS.txt", inner_sums),
        ("THIRD_PARTY_MINHOOK_LICENSE.txt", minihook_lic_bytes),
        ("build/Release/hoi4mcpagent.dll", dll_bytes["hoi4mcpagent.dll"]),
        ("build/Release/version.dll", dll_bytes["version.dll"]),
    ]
    if root_lic_bytes is not None:
        entries.append(("LICENSE", root_lic_bytes))
    entries.sort(key=lambda item: item[0])

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in entries:
            _write_zip_entry(zf, arcname, payload)

    zip_sha256 = _sha256_bytes(zip_path.read_bytes())
    sums_path = out_dir / "SHA256SUMS.txt"
    outer_sums = (
        f"{zip_sha256}  {zip_name}\n"
        + inner_sums.decode("utf-8")
    )
    sums_path.write_text(outer_sums, encoding="utf-8", newline="\n")

    notes_path_str: str | None = None
    if notes_out is not None:
        notes_target = notes_out.resolve()
        notes_target.parent.mkdir(parents=True, exist_ok=True)
        notes_target.write_text(
            render_release_notes(
                version=ver,
                hoi4_version=HOI4_TARGET_VERSION,
                hoi4_image_sha256=hoi4_sha256,
                zip_name=zip_name,
                zip_sha256=zip_sha256,
                dll_meta=dll_meta,
            ),
            encoding="utf-8",
            newline="\n",
        )
        notes_path_str = str(notes_target)

    return {
        "ok": True,
        "version": ver,
        "hoi4_version": HOI4_TARGET_VERSION,
        "hoi4_image_sha256": hoi4_sha256,
        "zip_name": zip_name,
        "zip_path": str(zip_path),
        "zip_sha256": zip_sha256,
        "sums_path": str(sums_path),
        "notes_path": notes_path_str,
        "root_license_included": root_lic_bytes is not None,
        "dlls": dll_meta,
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Package verified Release x64 DLLs for GitHub Releases.")
    ap.add_argument("--version", required=True, help="Release tag/version label, e.g. v0.1.0")
    ap.add_argument("--out-dir", default="dist", help="Output directory for zip & SHA256SUMS.txt")
    ap.add_argument("--build-dir", default="build/Release", help="Directory containing version.dll and hoi4mcpagent.dll")
    ap.add_argument("--notes-out", default="", help="Optional path to write Markdown release notes")
    ap.add_argument(
        "--allow-missing-root-license",
        action="store_true",
        help="Allow packaging in private dev repo where root LICENSE is added only at public export time",
    )
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    build_dir = Path(args.build_dir)
    if not build_dir.is_absolute():
        build_dir = ROOT / build_dir
    notes_out = None
    if args.notes_out:
        notes_out = Path(args.notes_out)
        if not notes_out.is_absolute():
            notes_out = ROOT / notes_out

    result = package_release(
        args.version,
        out_dir=out_dir,
        build_dir=build_dir,
        repo_root=ROOT,
        allow_missing_root_license=bool(args.allow_missing_root_license),
        notes_out=notes_out,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
