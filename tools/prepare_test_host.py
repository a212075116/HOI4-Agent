"""Stage a fresh private HOI4 host from the selected installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
CARRIER = ("version.dll", "hoi4mcpagent.dll")
RUNTIME_FILES = ("steam_api64.dll", "PDXSDK.dll", "icudtl.dat", "steam_appid.txt",
                 "settings-layout.json", "dlc_signature", "hoi4_branch.txt", "hoi4_rev.txt",
                 "clausewitz_branch.txt", "clausewitz_rev.txt", "checksum_manifest.txt")
ASSETS = ("assets", "browser", "cef", "common", "country_metadata", "dlc", "dlc_metadata",
          "events", "gfx", "history", "integrated_dlc", "interface", "localisation", "map",
          "music", "portraits", "sound", "soundtrack", "tutorial")
VOLUMES = ("sound_fx_volume", "music_volume", "master_volume", "ambient_volume",
           "voice_volume", "dev_master_volume", "ui_volume")


def required(path, reason):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"{reason}:{path.name}")
    return path


def stage_host(host, userdata, game, *, carrier_build=False, nosound=False, root=ROOT,
               build_dir=None, reports_root=None, system_version=None):
    import _winapi

    reports = (reports_root or root / "test/reports").resolve()
    host, userdata, game = map(Path.resolve, (host, userdata, game))
    for path in (host, userdata):
        if path == reports or not path.is_relative_to(reports) or os.path.lexists(path):
            raise ValueError("FRESH_PATH_INSIDE_PROJECT_REPORTS_REQUIRED")
    if host.is_relative_to(userdata) or userdata.is_relative_to(host):
        raise ValueError("HOST_AND_USERDATA_MUST_BE_SEPARATE")
    manifest_path = host.with_name(host.name + "-manifest.json")
    if os.path.lexists(manifest_path):
        raise ValueError("FRESH_MANIFEST_REQUIRED")

    sources = {"hoi4.exe": required(game / "hoi4.exe", "GAME_EXECUTABLE_REQUIRED")}
    settings_file = required(game / "launcher-settings.json", "PRIVATE_LAUNCHER_SETTINGS_REQUIRED")
    settings = json.loads(settings_file.read_text(encoding="utf-8-sig"))
    data_path = settings.get("gameDataPath") if isinstance(settings, dict) else None
    if not isinstance(data_path, str) or not data_path.strip() or "\0" in data_path:
        raise ValueError("INVALID_LAUNCHER_GAME_DATA_PATH")
    settings["gameDataPath"] = userdata.as_posix()

    forwarder = game / "version_real.dll"
    if not forwarder.is_file():
        forwarder = system_version or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/version.dll"
    sources["version_real.dll"] = required(forwarder, "VERSION_REAL_DLL_REQUIRED")
    carrier_dir = (build_dir or root / "build/Release") if carrier_build else game
    for name in CARRIER:
        sources[name] = required(carrier_dir / name, "PRIVATE_BUILD_ARTIFACT_REQUIRED" if carrier_build else "INSTALLED_CARRIER_REQUIRED")
    sources.update((name, game / name) for name in RUNTIME_FILES if (game / name).is_file())
    bindings = list((root / "bindings").iterdir())
    assets = [game / name for name in ASSETS if (game / name).is_dir()]
    if any(asset.resolve().parent != game for asset in assets):
        raise ValueError("ASSET_LINK_OUTSIDE_EXPECTED_ROOT")

    new_ancestors = []
    for base in (host, userdata):
        cur = base.parent
        while cur != reports and cur.is_relative_to(reports) and not os.path.lexists(cur):
            if cur not in new_ancestors:
                new_ancestors.append(cur)
            cur = cur.parent

    created = []
    manifest_created = False
    try:
        for path in (host, userdata):
            path.mkdir(parents=True)
            created.append(path)
        (host / "reports").mkdir()
        (userdata / "save games").mkdir()
        bind_dir = host / "hoi4mcpagent/bindings"
        bind_dir.mkdir(parents=True)
        for name, source in sources.items():
            shutil.copy2(source, host / name)
        for binding in bindings:
            if binding.is_file():
                shutil.copy2(binding, bind_dir / binding.name)
        (host / "launcher-settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
        (host / "userdir.txt").write_text(userdata.as_posix() + "\n", encoding="utf-8")
        prefs = 'gui={ language="l_english" }\ngraphics={ size={ x=1280 y=720 } fullScreen=no borderless=no }\n'
        if nosound:
            prefs += "".join(f"{key}=0.000000\n" for key in VOLUMES)
        (userdata / "settings.txt").write_text(prefs, encoding="ascii")
        links = []
        for source in assets:
            link = host / source.name
            _winapi.CreateJunction(str(source), str(link))
            links.append({"path": str(link), "target": str(source)})
        def hashes(directory):
            return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
                    for name in ("hoi4.exe", "version_real.dll", *CARRIER) if (directory / name).is_file()}
        manifest = {"host": str(host), "userdata": str(userdata), "asset_links": links,
                    "resource_sharing": "Asset junctions with private game root and userdata",
                    "installed_binaries": hashes(game), "staged_binaries": hashes(host)}
        with manifest_path.open("x", encoding="utf-8") as output:
            manifest_created = True
            json.dump(manifest, output, indent=2)
        return manifest
    except BaseException:
        if manifest_created and os.path.lexists(manifest_path):
            manifest_path.unlink()
        for path in reversed(created):
            if path.resolve() == path and path.is_relative_to(reports) and path != reports:
                shutil.rmtree(path)  # Python 3.8+ removes directory junctions without traversing them.
        for anc in sorted(new_ancestors, key=lambda p: len(p.parts), reverse=True):
            if os.path.lexists(anc) and anc.is_dir() and anc.is_relative_to(reports) and anc != reports:
                try:
                    anc.rmdir()
                except OSError:
                    pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--userdata", type=Path, required=True)
    parser.add_argument("--game", type=Path, default=ROOT.parent)
    parser.add_argument("--carrier-build", action="store_true")
    parser.add_argument("--nosound", action="store_true")
    args = parser.parse_args()
    try:
        manifest = stage_host(args.host, args.userdata, args.game, carrier_build=args.carrier_build, nosound=args.nosound)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps({k: manifest[k] for k in ("host", "userdata")}))


if __name__ == "__main__":
    main()
