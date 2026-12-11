#!/usr/bin/env python3
"""Pure-Python Home Screen backup & widget-preserving layout extractor (via pymobiledevice3 — no Apple Configurator)."""

import argparse
import json
import os
import pathlib
import subprocess
import sys

WIDGET_SLOTS = {"small": 4, "medium": 8, "large": 16, "extraLarge": 16}
NOT_APP_KEYS = ("elementType", "elements", "listType", "containerBundleIdentifier", "widgetIdentifier", "gridSize")


def resolve_python(workdir: pathlib.Path) -> str:
    marker = workdir / ".python_runtime"
    if marker.exists():
        p = marker.read_text().strip()
        if pathlib.Path(p).exists():
            return p
    for cand in [workdir / ".venv" / "bin" / "python3", workdir / ".venv" / "Scripts" / "python.exe"]:
        if cand.exists():
            return str(cand)
    return sys.executable


def is_widget_entry(item) -> bool:
    if not isinstance(item, dict):
        return False
    return (
        item.get("iconType") == "widget"
        or item.get("elementType") == "widget"
        or (bool(item.get("elements")) and item.get("iconType") == "custom")
    )


def is_folder_entry(item) -> bool:
    if not isinstance(item, dict) or is_widget_entry(item):
        return False
    if item.get("listType") == "folder" or item.get("iconType") == "folder":
        return True
    if item.get("bundleIdentifier") or item.get("displayIdentifier"):
        return False
    return any(item.get("iconLists") or [])


def parse_springboard_state(raw_state: list) -> tuple[list, dict, dict]:
    """
    Convert raw SpringBoard formatVersion=2 state into:
      - editable_layout: [dock, page1, page2, ...] using string tokens & ['Folder Name', ...]
      - entries_index: token -> {'raw': dict, 'displayName': str, 'kind': 'app'|'pinned'|'widget', 'slots': int}
      - display_names: token -> human-readable displayName
    """
    entries_index = {}
    display_names = {}
    seen_counts = {}
    widget_counter = 0

    def register_leaf(raw_item: dict) -> str | None:
        nonlocal widget_counter
        if is_widget_entry(raw_item):
            token = f"@widget:{widget_counter}"
            widget_counter += 1
            is_stack = raw_item.get("iconType") != "widget" and raw_item.get("elementType") != "widget"
            cbid = "Smart Stack" if is_stack else (
                raw_item.get("containerBundleIdentifier")
                or raw_item.get("bundleIdentifier")
                or raw_item.get("displayName")
                or "Widget"
            )
            gsize = raw_item.get("gridSize") or "small"
            slots = WIDGET_SLOTS.get(gsize, 16)
            label = f"Widget ({cbid}, {gsize}, {slots} slots)"
            entries_index[token] = {
                "raw": raw_item,
                "displayName": label,
                "kind": "widget",
                "gridSize": gsize,
                "slots": slots,
                "pinned": True,
            }
            display_names[token] = label
            return token

        bid = raw_item.get("bundleIdentifier")
        did = raw_item.get("displayIdentifier")
        base_id = bid or did
        if not base_id:
            return None

        # Disambiguate if a user placed multiple Home Screen copies of the same app
        count = seen_counts.get(base_id, 0) + 1
        seen_counts[base_id] = count
        token = base_id if count == 1 else f"{base_id}#{count}"
        pinned = (not bid) or (count > 1) or any(k in raw_item for k in NOT_APP_KEYS)
        dname = raw_item.get("displayName") or base_id

        entries_index[token] = {
            "raw": raw_item,
            "bundleId": bid or base_id,
            "displayName": dname,
            "kind": "pinned" if pinned else "app",
            "slots": 1,
            "pinned": pinned,
        }
        display_names[token] = dname
        return token

    editable_layout = []
    for page in raw_state:
        p_out = []
        for slot in page:
            if not isinstance(slot, dict):
                continue
            if is_folder_entry(slot):
                fname = slot.get("displayName") or "Folder"
                f_pages = []
                for subpage in slot.get("iconLists", []):
                    sp_tokens = []
                    for child in subpage:
                        if isinstance(child, dict):
                            tok = register_leaf(child)
                            if tok:
                                sp_tokens.append(tok)
                    if sp_tokens:
                        f_pages.append(sp_tokens)
                if not f_pages:
                    continue
                if len(f_pages) == 1:
                    p_out.append([fname] + f_pages[0])
                else:
                    p_out.append([fname] + f_pages)
            else:
                tok = register_leaf(slot)
                if tok:
                    p_out.append(tok)
        editable_layout.append(p_out)

    return editable_layout, entries_index, display_names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default="./iphone-layout", help="Directory to store backups and metadata")
    parser.add_argument("--overwrite-restore-point", action="store_true", help="Overwrite existing read-only restore point")
    args = parser.parse_args()

    workdir = pathlib.Path(args.workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    py_bin = resolve_python(workdir)

    # Run pure-Python pymobiledevice3 dump inside the target runtime
    dump_helper = (
        "import asyncio, json, sys\n"
        "from pathlib import Path\n"
        "from pymobiledevice3.lockdown import create_using_usbmux\n"
        "from pymobiledevice3.services.springboard import SpringBoardServicesService\n"
        "from pymobiledevice3.services.installation_proxy import InstallationProxyService\n"
        "workdir = Path(sys.argv[1])\n"
        "async def run():\n"
        "    async with await create_using_usbmux() as ld:\n"
        "        print('Connected to:', ld.all_values.get('DeviceName'), 'iOS', ld.all_values.get('ProductVersion'))\n"
        "        async with SpringBoardServicesService(ld) as sbs:\n"
        "            sp_state = await sbs.get_icon_state(format_version='2')\n"
        "        (workdir / 'springboard_state_live.json').write_text(\n"
        "            json.dumps(sp_state, indent=2, ensure_ascii=False, default=str) + '\\n'\n"
        "        )\n"
        "        async with InstallationProxyService(ld) as ips:\n"
        "            apps = await ips.get_apps(application_type='User')\n"
        "        installed_summary = [\n"
        "            {\n"
        "                'bundleIdentifier': bid,\n"
        "                'displayName': m.get('CFBundleDisplayName') or m.get('CFBundleName') or bid,\n"
        "                'itunesName': m.get('CFBundleName') or m.get('CFBundleDisplayName') or bid,\n"
        "                'bundleVersion': m.get('CFBundleShortVersionString') or m.get('CFBundleVersion') or '',\n"
        "            }\n"
        "            for bid, m in apps.items()\n"
        "        ]\n"
        "        (workdir / 'installed_apps.json').write_text(\n"
        "            json.dumps(installed_summary, indent=2, ensure_ascii=False) + '\\n'\n"
        "        )\n"
        "asyncio.run(run())\n"
    )
    proc = subprocess.run([py_bin, "-c", dump_helper, str(workdir)], text=True)
    if proc.returncode != 0:
        sys.exit("Error: Failed to dump Home Screen state via pymobiledevice3. Ensure device is unlocked & trusted over USB.")

    raw_state = json.loads((workdir / "springboard_state_live.json").read_text())
    editable_layout, entries_index, display_names = parse_springboard_state(raw_state)

    (workdir / "current_layout.json").write_text(json.dumps(editable_layout, indent=2, ensure_ascii=False) + "\n")
    (workdir / "raw_entries_index.json").write_text(json.dumps(entries_index, indent=2, ensure_ascii=False, default=str) + "\n")
    (workdir / "display_names.json").write_text(json.dumps(display_names, indent=2, ensure_ascii=False) + "\n")

    # Save immutable raw SpringBoard restore point (preserves widgets, Smart Stacks, folders, Web Clips & iconModDates!)
    rp_path = workdir / "restore_point_springboard.json"
    if not rp_path.exists() or args.overwrite_restore_point:
        if rp_path.exists():
            rp_path.chmod(0o644)
        rp_path.write_text(json.dumps(raw_state, indent=2, ensure_ascii=False, default=str) + "\n")
        rp_path.chmod(0o444)
        print(f"Created read-only SpringBoard restore point: {rp_path}")
    else:
        print(f"Preserved existing read-only restore point: {rp_path}")

    # Create pure-Python cross-platform restore_original.py + macOS/Linux restore_original.sh wrapper
    restore_py = workdir / "restore_original.py"
    restore_py.write_text(
        f"#!{py_bin}\n"
        "import asyncio, json, pathlib, sys\n"
        "from datetime import datetime\n"
        "from pymobiledevice3.lockdown import create_using_usbmux\n"
        "from pymobiledevice3.services.springboard import SpringBoardServicesService\n\n"
        "def rehydrate_dates(val):\n"
        "    if isinstance(val, list):\n"
        "        return [rehydrate_dates(x) for x in val]\n"
        "    if isinstance(val, dict):\n"
        "        out = {}\n"
        "        for k, v in val.items():\n"
        "            if k == 'iconModDate' and isinstance(v, str):\n"
        "                try:\n"
        "                    v = datetime.fromisoformat(v)\n"
        "                except ValueError:\n"
        "                    pass\n"
        "            else:\n"
        "                v = rehydrate_dates(v)\n"
        "            out[k] = v\n"
        "        return out\n"
        "    return val\n\n"
        "async def main():\n"
        "    here = pathlib.Path(__file__).resolve().parent\n"
        "    rp = here / 'restore_point_springboard.json'\n"
        "    state = rehydrate_dates(json.loads(rp.read_text()))\n"
        "    if not state or not any(state[1:]):\n"
        "        sys.exit('Error: Restore point is empty; refusing to write.')\n"
        "    async with await create_using_usbmux() as ld:\n"
        "        async with SpringBoardServicesService(ld) as sbs:\n"
        "            await sbs.set_icon_state(state)\n"
        "    print('Original Home Screen layout (including widgets & folders) restored!')\n\n"
        "if __name__ == '__main__':\n"
        "    asyncio.run(main())\n"
    )
    restore_py.chmod(0o755)

    restore_sh = workdir / "restore_original.sh"
    restore_sh.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        'DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"\n'
        f'"{py_bin}" "$DIR/restore_original.py"\n'
    )
    restore_sh.chmod(0o755)

    widgets = [k for k, v in entries_index.items() if v["kind"] == "widget"]
    print(
        f"Summary: 1 Dock + {max(0, len(editable_layout) - 1)} screens, "
        f"{len(entries_index)} items ({len(widgets)} widgets/stacks preserved)."
    )
    print(f"Rollback ready at: {restore_py} (or {restore_sh})")


if __name__ == "__main__":
    main()
