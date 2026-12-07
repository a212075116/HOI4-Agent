"""Unified zero-self-deception verification gate for HOI4-Agent-Bridge.

Runs every real offline check in one deterministic command:
1. Legacy & non-vision project contract (`tools/check_project.py`)
2. 1.20.1.0 cross-module consistency (151 C opcodes, 25 calculators, 9 macros, 12 MCP tools)
3. Full `unittest discover -s test/modules/agent_bridge -p "test_*.py"` (zero file skips!)
4. All 19 top-level `test/test_*.py` contract scripts
5. Own C/C++ source ASCII hygiene (`src/`, excluding third-party `minihook`)
6. Documentation UTF-8 & <= 300-line hygiene (`README.md` + `docs/*.md`)
7. Optional `--build`: MSBuild Release|x64 of `hoi4mcpagent.sln` + fresh compile & run of
   `observation_fixture.c` (`test_observation.py --fixture <fresh.exe>`, all 22/22 real C tests)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MSBUILD_DEFAULT = Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\MSBuild.exe")
VCVARS_DEFAULT = Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat")


def _run(cmd, *, cwd=ROOT, timeout=180):
    t0 = time.monotonic()
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return {
        "rc": p.returncode,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "stdout": p.stdout,
        "stderr": p.stderr,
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
    missing_ops = sorted(set(range(1, 152)) - op_nums)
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
    return True, f"opcodes=1..151 (complete), calculators={len(calcs)}, macros={len(macros)}, mcp=12t/8r/4p, 0 silent except:pass"


def check_cpp_ascii() -> tuple[bool, str]:
    bad = []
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
    if bad:
        return False, f"non_ascii_files={bad}"
    return True, f"{count} own C/C++ source files strictly ASCII"


def check_rva_1201_hygiene() -> tuple[bool, str]:
    adapter = ROOT / "src/plugin/adapter"
    hdr = adapter / "offsets_1201.h"
    if not hdr.is_file():
        return False, "missing src/plugin/adapter/offsets_1201.h"
    text = hdr.read_text(encoding="ascii")
    entries = re.findall(r"^\s*static\s+const\s+unsigned\s+(kRva1201_[A-Za-z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)u\s*;", text, re.MULTILINE)
    if len(entries) < 200:
        return False, f"unexpectedly_few_offsets={len(entries)}"
    names = [n for n, _ in entries]
    vals = [v.lower() for _, v in entries]
    dup_names = sorted({n for n in names if names.count(n) > 1})
    dup_vals = sorted({v for v in vals if vals.count(v) > 1})
    if dup_names or dup_vals:
        return False, f"duplicates names={dup_names} vals={dup_vals}"
    migrated = (
        "equipment_designer_binding.inc",
        "intelligence_agency_binding.inc",
        "invasion_and_paradrop_binding.inc",
        "market_and_aid_binding.inc",
        "occupation_and_dlc_binding.inc",
        "officer_and_mio_binding.inc",
        "peace_binding.inc",
        "plan1_combat_prod_binding.inc",
        "plan1_diplo_market_binding.inc",
        "plan1_navy_air_con_binding.inc",
    )
    raw_pat = re.compile(r"g_base\s*\+\s*0x[0-9A-Fa-f]+")
    raw_hits = []
    for fn in migrated:
        code_lines = [l.split("//")[0] for l in (adapter / fn).read_text(encoding="ascii").splitlines()]
        hits = raw_pat.findall("\n".join(code_lines))
        if hits:
            raw_hits.append(f"{fn}:{len(hits)}")
    if raw_hits:
        return False, f"raw_gbase_rvas_found={raw_hits}"
    return True, f"offsets_1201.h={len(entries)} unique RVAs, 0 raw g_base+0x across {len(migrated)} 1.20.1.0 .inc files"


def check_docs_hygiene() -> tuple[bool, str]:
    files = list((ROOT / "docs").glob("*.md")) + [ROOT / "README.md"]
    over = []
    for p in files:
        lines = p.read_text(encoding="utf-8").splitlines()
        if len(lines) > 300:
            over.append((p.relative_to(ROOT).as_posix(), len(lines)))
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
    if not VCVARS_DEFAULT.is_file():
        return False, f"vcvars64.bat not found at {VCVARS_DEFAULT}"
    with tempfile.TemporaryDirectory(prefix="hoi4_obs_fix_") as td:
        out_exe = Path(td) / "observation_fixture.exe"
        stubs_c = Path(td) / "missing_stubs.c"
        obs_c = ROOT / "src/plugin/agent_bridge/observation.c"
        fix_c = ROOT / "test/modules/agent_bridge/observation_fixture.c"
        hdr_h = ROOT / "src/plugin/adapter/native_adapter.h"
        stubs_c.write_text(_generate_missing_adapter_stubs(fix_c, hdr_h), encoding="ascii")
        inc_a = ROOT / "src/plugin/agent_bridge"
        inc_b = ROOT / "src/plugin/adapter"
        cmd = (
            f'cmd /d /s /c ""{VCVARS_DEFAULT}" >nul && '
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
    if not VCVARS_DEFAULT.is_file():
        return False, f"vcvars64.bat not found at {VCVARS_DEFAULT}"
    with tempfile.TemporaryDirectory(prefix="hoi4_unit_fix_") as td:
        out_exe = Path(td) / "full_unit_fixture.exe"
        fix_cpp = ROOT / "test/modules/agent_bridge/full_unit_fixture.cpp"
        inc_a = ROOT / "src/plugin/agent_bridge"
        cmd = (
            f'cmd /d /s /c ""{VCVARS_DEFAULT}" >nul && '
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
    parser = argparse.ArgumentParser(description="Run full HOI4-Agent-Bridge verification suite.")
    parser.add_argument("--build", action="store_true", help="Also run MSBuild Release|x64 and fresh native observation_fixture.c test")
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

    # 7. Optional native MSBuild + fresh C fixture compile/test
    if args.build:
        msbuild = MSBUILD_DEFAULT if MSBUILD_DEFAULT.is_file() else Path("msbuild")
        mb = _run([str(msbuild), str(ROOT / "hoi4mcpagent.sln"), "/p:Configuration=Release", "/p:Platform=x64", "/m", "/nologo", "/v:minimal"], timeout=180)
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
