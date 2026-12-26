"""Unified zero-self-deception verification gate for HOI4-Agent-Bridge.

Runs every real offline check in one deterministic command (8 offline / 11 with `--build`):
1. Legacy & non-vision project contract (`tools/check_project.py`)
2. Protocol single-source-of-truth parity (`tools/gen_protocol.py --check`)
3. 1.20.1.0 & MCP consistency (154 C opcodes, 25 calculators, 9 macros, 12 MCP tools, 0 silent except:pass)
4. Full `unittest discover -s test/modules/agent_bridge -p "test_*.py"` (zero file skips!)
5. All 19 top-level `test/test_*.py` contract scripts
6. Own C/C++ source ASCII hygiene (`src/`, excluding third-party `minihook`)
7. 1.20.1.0 RVA consolidation hygiene (`src/plugin/adapter/offsets_1201.h` + 10 `.inc` modules)
8. Documentation UTF-8 & <= 300-line hygiene (`README.md` + `docs/*.md`)
9. Optional `--build`: MSBuild Release|x64 (`hoi4mcpagent.sln`), fresh `observation_fixture.c` (22/22),
   and fresh `full_unit_fixture.cpp` (division request shapes)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MSBUILD_DEFAULT = Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\MSBuild.exe")
VCVARS_DEFAULT = Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat")


def _find_vcvars64() -> Path | None:
    """Locate vcvars64.bat across VS 2022/2019 Community, Professional, Enterprise, BuildTools, or vswhere."""
    for year in ("2022", "2019"):
        for edition in ("Enterprise", "Professional", "Community", "BuildTools"):
            cand = Path(rf"C:\Program Files\Microsoft Visual Studio\{year}\{edition}\VC\Auxiliary\Build\vcvars64.bat")
            if cand.is_file():
                return cand
            cand86 = Path(rf"C:\Program Files (x86)\Microsoft Visual Studio\{year}\{edition}\VC\Auxiliary\Build\vcvars64.bat")
            if cand86.is_file():
                return cand86
    vswhere = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    if vswhere.is_file():
        try:
            out = subprocess.check_output(
                [str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            ).strip()
            if out:
                cand = Path(out) / "VC/Auxiliary/Build/vcvars64.bat"
                if cand.is_file():
                    return cand
        except Exception:
            pass
    return VCVARS_DEFAULT if VCVARS_DEFAULT.is_file() else None


def _find_msbuild() -> str:
    if shutil.which("msbuild"):
        return "msbuild"
    for edition in ("Enterprise", "Professional", "Community", "BuildTools"):
        cand = Path(rf"C:\Program Files\Microsoft Visual Studio\2022\{edition}\MSBuild\Current\Bin\MSBuild.exe")
        if cand.is_file():
            return str(cand)
    return str(MSBUILD_DEFAULT)


def _run(cmd, *, cwd=ROOT, timeout=180):
    t0 = time.monotonic()
    env = dict(os.environ, PYTHONUTF8="1")
    try:
        p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return {
            "rc": p.returncode,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "stdout": p.stdout,
            "stderr": p.stderr,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "rc": 124,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "stdout": (exc.stdout or "") if isinstance(exc.stdout, str) else "",
            "stderr": f"TIMEOUT_EXPIRED ({timeout}s)",
        }


def check_1201_contracts() -> tuple[bool, str]:
    sys.path.insert(0, str(ROOT / "tools"))
    sys.path.insert(0, str(ROOT / "test" / "modules" / "agent_bridge"))
    import hoi4_calculators
    import mcp_macros
    import mcp_server

    ap = (ROOT / "src/plugin/agent_bridge/opcodes_gen.h").read_text(encoding="ascii")
    op_nums = {
        int(m.group(2))
        for m in re.finditer(r"#define\s+(AA_[A-Z0-9_]+)\s+(\d+)u?\b", ap)
    }
    missing_ops = sorted(set(range(1, 155)) - op_nums)
    calcs = [c for c in hoi4_calculators.VALID_CALCULATORS if c != "all_summary"]
    macros = list(mcp_macros.VALID_MACROS)
    tools_map = {t["name"]: t for t in mcp_server.TOOL_SPECS}
    calc_enum = tools_map["hoi4_calculate"]["inputSchema"]["properties"]["calculator"]["enum"]
    macro_enum = tools_map["hoi4_macro"]["inputSchema"]["properties"]["macro"]["enum"]

    errors = []
    if missing_ops:
        errors.append(f"missing_opcodes={missing_ops}")
    if len(calcs) != 25:
        errors.append(f"expected_25_calculators_got={len(calcs)}")
    if list(calc_enum) != list(hoi4_calculators.VALID_CALCULATORS):
        errors.append("mcp_calculate_enum_drift")
    if len(macros) != 9:
        errors.append(f"expected_9_macros_got={len(macros)}")
    if list(macro_enum) != macros:
        errors.append("mcp_macro_enum_drift")
    if len(mcp_server.TOOL_SPECS) != 12 or len(mcp_server.RESOURCE_SPECS) != 8 or len(mcp_server.PROMPT_SPECS) != 4:
        errors.append(f"mcp_surface_drift={len(mcp_server.TOOL_SPECS)}/{len(mcp_server.RESOURCE_SPECS)}/{len(mcp_server.PROMPT_SPECS)}")
    import ast
    for mod_name in ("mcp_server.py", "mcp_schemas.py", "mcp_fast_batch.py", "mcp_wait_loop.py"):
        mp = ROOT / "tools" / mod_name
        mt = ast.parse(mp.read_text(encoding="utf-8"))
        silent = [
            n.lineno
            for n in ast.walk(mt)
            if isinstance(n, ast.ExceptHandler) and len(n.body) == 1 and isinstance(n.body[0], ast.Pass)
        ]
        if silent:
            errors.append(f"silent_except_pass:{mod_name}:{silent}")
    if errors:
        return False, "; ".join(errors)
    return True, f"opcodes=1..154 (complete), calculators={len(calcs)}, macros={len(macros)}, mcp=12t/8r/4p, 0 silent except:pass"


def check_cpp_ascii() -> tuple[bool, str]:
    bad = []
    hardcoded_name = []
    hardcoded_re = re.compile(rb"strstr\s*\([^;\n]*HOI4-Agent-Bridge")
    count = 0
    for p in (ROOT / "src").rglob("*"):
        if not p.is_file() or "minihook" in p.parts:
            continue
        if p.suffix.lower() not in (".c", ".cpp", ".h", ".inc", ".def"):
            continue
        count += 1
        raw = p.read_bytes()
        if any(b >= 128 for b in raw):
            bad.append(p.relative_to(ROOT).as_posix())
        if hardcoded_re.search(raw):
            hardcoded_name.append(p.relative_to(ROOT).as_posix())
    if bad:
        return False, f"non_ascii_files={bad}"
    if hardcoded_name:
        return False, f"hardcoded_repo_name_strstr={hardcoded_name}"
    return True, f"{count} own C/C++ source files strictly ASCII (0 hardcoded repo-name path checks)"


def check_rva_1201_hygiene() -> tuple[bool, str]:
    adapter = ROOT / "src/plugin/adapter"
    hdr = adapter / "offsets_1201.h"
    if not hdr.is_file():
        return False, "missing src/plugin/adapter/offsets_1201.h"
    try:
        text = hdr.read_text(encoding="ascii")
    except UnicodeDecodeError as exc:
        return False, f"non_ascii_offsets_1201:{exc}"
    entries = re.findall(r"^\s*static\s+const\s+unsigned\s+(kRva1201_[A-Za-z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)u\s*;", text, re.MULTILINE)
    if len(entries) < 200:
        return False, f"unexpectedly_few_offsets={len(entries)}"
    names = [n for n, _ in entries]
    vals = [int(v, 16) for _, v in entries]
    dup_names = sorted({n for n in names if names.count(n) > 1})
    dup_vals = sorted({hex(v) for v in vals if vals.count(v) > 1})
    if dup_names or dup_vals:
        return False, f"duplicates names={dup_names} vals={dup_vals}"
    migrated = (
        "equipment_designer_binding.inc",
        "event_effect_tree.inc",
        "intelligence_agency_binding.inc",
        "invasion_and_paradrop_binding.inc",
        "market_and_aid_binding.inc",
        "occupation_and_dlc_binding.inc",
        "officer_and_mio_binding.inc",
        "peace_binding.inc",
        "plan1_combat_prod_binding.inc",
        "plan1_diplo_market_binding.inc",
        "plan1_navy_air_con_binding.inc",
        "test_fastsim_and_fixture.inc",
    )
    block_comment_re = re.compile(r"/\*.*?\*/", re.DOTALL)
    raw_pat = re.compile(r"g_base\s*\+\s*(?:\([^)]*\)\s*)*0x[0-9A-Fa-f]+|0x[0-9A-Fa-f]+u?\s*\+\s*g_base")
    bare_krva_pat = re.compile(r"(?<!A1201\()\b(kRva1201_[A-Za-z0-9_]+)\b")
    raw_hits = []
    bare_hits = []
    for fn in migrated:
        try:
            raw_txt = (adapter / fn).read_text(encoding="ascii")
        except UnicodeDecodeError as exc:
            return False, f"non_ascii_inc:{fn}:{exc}"
        stripped = block_comment_re.sub("", raw_txt)
        code_lines = [l.split("//")[0] for l in stripped.splitlines()]
        joined = "\n".join(code_lines)
        hits = raw_pat.findall(joined)
        if hits:
            raw_hits.append(f"{fn}:{len(hits)}")
        bhits = bare_krva_pat.findall(joined)
        if bhits:
            bare_hits.append(f"{fn}:{len(bhits)}")
    if raw_hits:
        return False, f"raw_gbase_rvas_found={raw_hits}"
    if bare_hits:
        return False, f"bare_kRva1201_not_wrapped_in_A1201={bare_hits}"

    map1202_hdr = adapter / "rva_map_1202.h"
    if not map1202_hdr.is_file():
        return False, "missing src/plugin/adapter/rva_map_1202.h"
    try:
        m2_txt = map1202_hdr.read_text(encoding="ascii")
    except UnicodeDecodeError as exc:
        return False, f"non_ascii_rva_map_1202:{exc}"
    m2_pairs = [
        (int(a, 16), int(b, 16))
        for a, b in re.findall(r"\{\s*(0x[0-9A-Fa-f]+)u\s*,\s*(0x[0-9A-Fa-f]+)u\s*\}", m2_txt)
    ]
    m2_keys = [a for a, _ in m2_pairs]
    if len(m2_pairs) < 900 or m2_keys != sorted(set(m2_keys)):
        return False, f"invalid_rva_map_1202_sort_or_size={len(m2_pairs)}"
    m2_key_set = set(m2_keys)
    missing_1202 = [n for n, v in zip(names, vals) if v not in m2_key_set]
    if missing_1202:
        return False, f"offsets_1201_missing_in_rva_map_1202={missing_1202[:5]}"
    # Validate data-driven bindings/*.vprofile files (strictly ASCII, sorted RVAs, 7 event + 20 UI witnesses)
    prof_files = sorted((ROOT / "bindings").glob("*.vprofile"))
    for pf in prof_files:
        raw_b = pf.read_bytes()
        if any(b == 0 or b > 127 for b in raw_b):
            return False, f"non_ascii_profile={pf.name}"
        kv = {}
        rvas_p = []
        ev_cnt = 0
        ui_cnt = 0
        for ln in raw_b.decode("ascii").splitlines():
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if "=" not in s:
                return False, f"bad_profile_line={pf.name}:{s[:40]}"
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if k in kv:
                return False, f"dup_profile_key={pf.name}:{k}"
            kv[k] = v
            if k.startswith("rva."):
                rvas_p.append(int(k[4:], 0))
            elif k.startswith("event_witness."):
                ev_cnt += 1
            elif k.startswith("ui_witness."):
                ui_cnt += 1
        if kv.get("schema") != "1" or kv.get("contract") != "version_profile_v1" or kv.get("image_sha256") != pf.stem:
            return False, f"bad_profile_header={pf.name}"
        if len(rvas_p) < 1000 or rvas_p != sorted(set(rvas_p)) or ev_cnt != 7 or ui_cnt != 20:
            return False, f"incomplete_profile={pf.name}:rvas={len(rvas_p)}:ev={ev_cnt}:ui={ui_cnt}"
    return True, (
        f"offsets_1201.h={len(entries)} unique RVAs, rva_map_1202.h={len(m2_pairs)} pairs, "
        f"profiles={len(prof_files)}, 0 raw g_base+0x & 0 bare kRva1201 across {len(migrated)} .inc files"
    )


def check_docs_hygiene() -> tuple[bool, str]:
    files = list((ROOT / "docs").glob("*.md")) + [ROOT / "README.md"]
    over = []
    bad_enc = []
    for p in files:
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            bad_enc.append(p.relative_to(ROOT).as_posix())
            continue
        if len(lines) > 300:
            over.append((p.relative_to(ROOT).as_posix(), len(lines)))
    if bad_enc:
        return False, f"docs_not_utf8={bad_enc}"
    if over:
        return False, f"docs_over_300_lines={over}"
    return True, f"{len(files)} Markdown docs UTF-8 & <=300 lines"


def _generate_missing_adapter_stubs(fixture_src: Path, header_src: Path) -> str:
    """Generate minimal C stubs for NativeAdapter_* symbols declared in native_adapter.h but absent from observation_fixture.c."""
    fix_txt = fixture_src.read_text(encoding="ascii")
    defined = set(re.findall(r"\b(NativeAdapter_[A-Za-z0-9_]+)\s*\(", fix_txt))
    # Only count actual function definitions (followed by '{'), not prototypes
    defined = set(re.findall(r"\b(NativeAdapter_[A-Za-z0-9_]+)\s*\([^;{}]*\)\s*\{", fix_txt))
    hdr_txt = header_src.read_text(encoding="ascii")
    lines = ['#include <stdint.h>', '#include <stddef.h>', '#include "native_adapter.h"']
    seen = set()
    for m in re.finditer(r"^\s*(int|unsigned int|unsigned|void\*|void)\s+(NativeAdapter_[A-Za-z0-9_]+)\s*\(([^;{}]*)\)\s*;", hdr_txt, re.MULTILINE):
        ret_t, name, raw_params = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
        if name in defined or name in seen:
            continue
        seen.add(name)
        if not raw_params or raw_params == "void":
            sig_params = "void"
            unused = ""
        else:
            p_parts = [p.strip() for p in raw_params.split(",") if p.strip()]
            named = []
            un = []
            for idx, pp in enumerate(p_parts):
                pname = f"p{idx}"
                # Insert parameter name if prototype only had type, or replace trailing identifier
                if re.search(r"[A-Za-z_][A-Za-z0-9_]*$", pp) and not re.search(r"\b(int|char|void|long|short|unsigned|signed|size_t|uint64_t|int64_t|uint32_t|int32_t|double|float)$", pp):
                    tok = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", pp).group(1)
                    named.append(pp)
                    un.append(f"(void){tok};")
                else:
                    named.append(f"{pp} {pname}")
                    un.append(f"(void){pname};")
            sig_params = ", ".join(named)
            unused = " ".join(un)
        body_ret = "" if ret_t == "void" else ("return NULL;" if ret_t == "void*" else "return 0;")
        lines.append(f"{ret_t} {name}({sig_params}) {{ {unused} {body_ret} }}")
    return "\n".join(lines) + "\n"


def run_fresh_observation_fixture() -> tuple[bool, str]:
    vcvars = _find_vcvars64()
    if vcvars is None:
        return False, "vcvars64.bat not found across VS 2022/2019 installations"
    with tempfile.TemporaryDirectory(prefix="hoi4_obs_fix_") as td:
        out_exe = Path(td) / "observation_fixture.exe"
        stubs_c = Path(td) / "missing_stubs.c"
        fix_c = ROOT / "test/modules/agent_bridge/observation_fixture.c"
        hdr_h = ROOT / "src/plugin/adapter/native_adapter.h"
        stubs_c.write_text(_generate_missing_adapter_stubs(fix_c, hdr_h), encoding="ascii")
        inc_a = ROOT / "src/plugin/agent_bridge"
        inc_b = ROOT / "src/plugin/adapter"
        cmd = (
            f'cmd /d /s /c ""{vcvars}" >nul && '
            f'cl /nologo /TC /O2 /I"{inc_a}" /I"{inc_b}" "{fix_c}" "{stubs_c}" '
            f'/Fe:"{out_exe}" /Fo:"{td}\\\\" /link advapi32.lib"'
        )
        bld = _run(cmd, cwd=Path(td), timeout=120)
        if bld["rc"] != 0 or not out_exe.is_file():
            return False, f"compile_failed rc={bld['rc']}: {(bld['stdout'] + bld['stderr'])[-360:].strip()}"
        tst = _run([sys.executable, str(ROOT / "test/modules/agent_bridge/test_observation.py"), "--fixture", str(out_exe)], timeout=60)
        if tst["rc"] != 0:
            return False, f"fixture_test_failed rc={tst['rc']}: {(tst['stdout'] + tst['stderr'])[-400:].strip()}"
        m = re.search(r"Ran (\d+) tests", tst["stderr"] + tst["stdout"])
        n = m.group(1) if m else "?"
        return True, f"compiled fresh observation_fixture.exe & passed {n}/{n} tests ({tst['elapsed_s']}s)"


def run_protocol_shape_cpp_fixture() -> tuple[bool, str]:
    vcvars = _find_vcvars64()
    if vcvars is None:
        return False, "vcvars64.bat not found across VS 2022/2019 installations"
    with tempfile.TemporaryDirectory(prefix="hoi4_unit_fix_") as td:
        out_exe = Path(td) / "full_unit_fixture.exe"
        fix_cpp = ROOT / "test/modules/agent_bridge/full_unit_fixture.cpp"
        inc_a = ROOT / "src/plugin/agent_bridge"
        cmd = (
            f'cmd /d /s /c ""{vcvars}" >nul && '
            f'cl /nologo /EHsc /O2 /DFULL_UNIT_SOURCE_AVAILABLE /I"{inc_a}" "{fix_cpp}" '
            f'/Fe:"{out_exe}" /Fo:"{td}\\\\"'
        )
        bld = _run(cmd, cwd=Path(td), timeout=60)
        if bld["rc"] != 0 or not out_exe.is_file():
            return False, f"compile_failed rc={bld['rc']}: {(bld['stdout'] + bld['stderr'])[-300:].strip()}"
        run_r = _run([str(out_exe)], cwd=Path(td), timeout=30)
        if run_r["rc"] != 0:
            return False, f"fixture_failed rc={run_r['rc']}: {(run_r['stdout'] + run_r['stderr'])[-300:].strip()}"
        return True, f"compiled & passed full_unit_fixture.cpp ({run_r['stdout'].strip() or 'OK'})"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="Run full HOI4-Agent-Bridge verification suite.")
    parser.add_argument("--build", action="store_true", help="Also run MSBuild Release|x64 and fresh native C/C++ fixture tests")
    args = parser.parse_args()

    results = []

    def record(name: str, ok: bool, detail: str):
        results.append((name, ok, detail))
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] {name}: {detail}")

    # 1. check_project.py
    cp = _run([sys.executable, str(ROOT / "tools/check_project.py")])
    try:
        cp_j = json.loads(cp["stdout"].strip())
        record("check_project", cp["rc"] == 0 and cp_j.get("ok") is True, f"checks={cp_j.get('checks')} ({cp['elapsed_s']}s)")
    except Exception:
        record("check_project", False, (cp["stdout"] + cp["stderr"])[:240].strip())

    # 2. Protocol single-source-of-truth parity (`gen_protocol.py --check`)
    gp = _run([sys.executable, str(ROOT / "tools/gen_protocol.py"), "--check"])
    record("protocol_ssot_sync", gp["rc"] == 0, (gp["stdout"] + gp["stderr"]).strip())

    # 3. 1.20.1.0 & MCP contract consistency
    ok_c, det_c = check_1201_contracts()
    record("contracts_1201_mcp", ok_c, det_c)

    # 3. Full unittest discover on test/modules/agent_bridge (ZERO skipped files!)
    ud = _run([sys.executable, "-m", "unittest", "discover", "-s", "test/modules/agent_bridge", "-p", "test_*.py"], timeout=180)
    tail = (ud["stderr"] or ud["stdout"]).strip().splitlines()
    summary_line = " | ".join(tail[-3:]) if tail else f"rc={ud['rc']}"
    record("unittest_agent_bridge", ud["rc"] == 0, f"{summary_line} ({ud['elapsed_s']}s)")
    if ud["rc"] != 0:
        err_blob = (ud["stderr"] or ud["stdout"] or "").strip()
        sep_idx = err_blob.find("=" * 40)
        snippet = err_blob[sep_idx:] if sep_idx >= 0 else err_blob[-4000:]
        print("--- unittest_agent_bridge failure details ---")
        print(snippet[-4000:])
        print("--- end failure details ---")

    # 4. All 19 top-level test/test_*.py contract scripts
    top_files = sorted((ROOT / "test").glob("test_*.py"))
    top_bad = []
    top_errs = []
    t0 = time.monotonic()
    for tf in top_files:
        tr = _run([sys.executable, str(tf)], timeout=30)
        if tr["rc"] != 0:
            top_bad.append(f"{tf.name}(rc={tr['rc']})")
            top_errs.append((tf.name, (tr["stdout"] + "\n" + tr["stderr"]).strip()[-800:]))
    record(
        "top_level_contract_tests",
        not top_bad,
        f"{len(top_files) - len(top_bad)}/{len(top_files)} passed ({round(time.monotonic() - t0, 2)}s)"
        + (f" failed={top_bad}" if top_bad else ""),
    )
    for fname, detail in top_errs:
        print(f"--- {fname} failure ---\n{detail}\n--- end {fname} ---")

    # 5. C/C++ ASCII hygiene
    ok_a, det_a = check_cpp_ascii()
    record("cpp_ascii_hygiene", ok_a, det_a)

    # 5b. 1.20.1.0 RVA consolidation hygiene
    ok_r, det_r = check_rva_1201_hygiene()
    record("rva_1201_hygiene", ok_r, det_r)

    # 6. Docs <= 300 lines hygiene
    ok_d, det_d = check_docs_hygiene()
    record("docs_hygiene", ok_d, det_d)

    # 7. Optional native MSBuild + fresh C/C++ fixture compile/test
    if args.build:
        msbuild = _find_msbuild()
        mb = _run([msbuild, str(ROOT / "hoi4mcpagent.sln"), "/p:Configuration=Release", "/p:Platform=x64", "/m", "/nologo", "/v:minimal"], timeout=180)
        ok_mb = mb["rc"] == 0 and (ROOT / "build/Release/version.dll").is_file() and (ROOT / "build/Release/hoi4mcpagent.dll").is_file()
        record("msbuild_release_x64", ok_mb, f"rc={mb['rc']} ({mb['elapsed_s']}s)" + ("" if ok_mb else f" {(mb['stdout'] + mb['stderr'])[-260:].strip()}"))

        ok_f, det_f = run_fresh_observation_fixture()
        record("native_observation_fixture", ok_f, det_f)

        ok_p, det_p = run_protocol_shape_cpp_fixture()
        record("native_protocol_shape_fixture", ok_p, det_p)

    all_ok = all(ok for _, ok, _ in results)
    passed_cnt = sum(1 for _, ok, _ in results if ok)
    print(f"\nSUMMARY: {passed_cnt}/{len(results)} gates passed.")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
