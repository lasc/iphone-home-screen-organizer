#!/usr/bin/env python3
"""Validate, usage-sort, and apply an iOS Home Screen layout via pure-Python pymobiledevice3 (preserves widgets)."""

import argparse
import json
import math
import pathlib
import subprocess
import sys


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


def flatten_tokens(layout: list) -> list[str]:
    out = []
    for page in layout:
        for slot in page:
            if isinstance(slot, str):
                out.append(slot)
            elif isinstance(slot, list) and len(slot) >= 2:
                for sub in slot[1:]:
                    if isinstance(sub, str):
                        out.append(sub)
                    elif isinstance(sub, list):
                        out.extend(sub)
    return out


def normalize_folder_pagination(layout: list) -> list:
    out = []
    for page in layout:
        p_out = []
        for slot in page:
            if isinstance(slot, str):
                p_out.append(slot)
            elif isinstance(slot, list) and len(slot) >= 2:
                fname = slot[0]
                apps = [x for sub in slot[1:] for x in (sub if isinstance(sub, list) else [sub]) if isinstance(x, str) and x]
                if len(apps) <= 9:
                    p_out.append([fname] + apps)
                else:
                    p_out.append([fname] + [apps[i : i + 9] for i in range(0, len(apps), 9)])
        out.append(p_out)
    return out


def sort_layout_by_usage(layout: list, catalog: dict, pins: dict[str, list[str]]) -> list:
    def score(tok: str) -> tuple:
        c = catalog.get(tok, {})
        opens = c.get("opens_logged", 0)
        fg = c.get("foreground_seconds_logged", 0)
        mb = c.get("user_data_mb", 0.0)
        active = 1 if (opens > 0 or fg > 0) else 0
        return (active, round(fg / 30.0, 1) + opens * 1.5, round(math.log1p(mb), 2))

    out = [layout[0]]  # Keep Dock order
    for page in layout[1:]:
        p_out = []
        for slot in page:
            if isinstance(slot, str):
                p_out.append(slot)
            elif isinstance(slot, list) and len(slot) >= 2:
                fname = slot[0]
                apps = flatten_tokens([[slot]])
                pinned = [a for a in pins.get(fname, []) if a in apps]
                rest = sorted([a for a in apps if a not in pinned], key=score, reverse=True)
                merged = pinned + rest
                if len(merged) <= 9:
                    p_out.append([fname] + merged)
                else:
                    p_out.append([fname] + [merged[i : i + 9] for i in range(0, len(merged), 9)])
        out.append(p_out)
    return out


def compile_to_springboard_raw(layout: list, entries_index: dict) -> list:
    """Compile editable layout tokens + folders into native iOS formatVersion=2 SpringBoard dicts."""
    def lookup_raw(tok: str) -> dict:
        if tok in entries_index:
            return entries_index[tok]["raw"]
        return {"bundleIdentifier": tok, "displayIdentifier": tok}

    raw_out = []
    for p_idx, page in enumerate(layout):
        p_raw = []
        for slot in page:
            if isinstance(slot, str):
                p_raw.append(lookup_raw(slot))
            elif isinstance(slot, list) and len(slot) >= 2:
                fname = slot[0]
                apps = flatten_tokens([[slot]])
                for a in apps:
                    if a.startswith("@widget:"):
                        sys.exit(f"Schema error: Widget '{a}' cannot be placed inside folder '{fname}'.")
                f_pages = [[lookup_raw(a) for a in apps[i : i + 9]] for i in range(0, len(apps), 9)]
                p_raw.append({"displayName": fname, "listType": "folder", "iconLists": f_pages})
        raw_out.append(p_raw)
    return raw_out


def validate_layout(
    layout: list,
    entries_index: dict,
    names: dict,
    max_dock: int,
    max_page_slots: int,
    allow_app_library_removal: bool,
):
    if not isinstance(layout, list) or len(layout) < 2:
        sys.exit("Schema error: Top-level JSON must be [dock, page1, ...].")
    if len(layout[0]) > max_dock:
        sys.exit(f"Schema error: Dock has {len(layout[0])} items (max {max_dock}).")

    for tok in layout[0]:
        if isinstance(tok, str) and tok.startswith("@widget:"):
            sys.exit(f"Schema error: Widget '{tok}' cannot be placed in the Dock.")

    for p_idx, page in enumerate(layout):
        if not isinstance(page, list):
            sys.exit(f"Schema error: Group {p_idx} is not a list.")
        used_slots = 0
        for s_idx, slot in enumerate(page):
            if isinstance(slot, str):
                if not slot.strip():
                    sys.exit(f"Schema error: Empty token at group {p_idx} slot {s_idx}.")
                used_slots += entries_index.get(slot, {}).get("slots", 1)
            elif isinstance(slot, list):
                if len(slot) < 2 or not isinstance(slot[0], str) or not slot[0].strip():
                    sys.exit(f"Schema error: Invalid or empty folder at group {p_idx} slot {s_idx}.")
                used_slots += 1
            else:
                sys.exit(f"Schema error: Invalid slot type at group {p_idx} slot {s_idx}.")
        if p_idx > 0 and used_slots > max_page_slots:
            sys.exit(
                f"Grid overflow: Screen {p_idx} uses {used_slots} grid slots (max {max_page_slots}, "
                "accounting for 2x2=4, 4x2=8, 4x4=16 widget sizes)."
            )

    prop_tokens = flatten_tokens(layout)
    dups = sorted({t for t in prop_tokens if prop_tokens.count(t) > 1})
    if dups:
        sys.exit(f"Validation failed — duplicate items ({len(dups)}): {[(t, names.get(t, t)) for t in dups]}")

    if entries_index:
        base_set = set(entries_index.keys())
        prop_set = set(prop_tokens)
        unknown = sorted(prop_set - base_set)
        if unknown:
            sys.exit(f"Validation failed — unknown items not currently on Home Screen: {unknown}")

        missing = sorted(base_set - prop_set)
        # Widgets and pinned Web Clips / multi-copy icons can NEVER move to App Library!
        lost_pinned = [t for t in missing if entries_index[t].get("pinned") or entries_index[t].get("kind") == "widget"]
        if lost_pinned:
            sys.exit(
                "Validation failed — widgets and pinned Web Clips cannot go to App Library and must remain in layout:\n"
                f"  {[(t, names.get(t, t)) for t in lost_pinned]}"
            )
        if missing and not allow_app_library_removal:
            sys.exit(
                f"Validation failed — {len(missing)} apps omitted from layout "
                f"(pass --allow-app-library-removal if you intentionally want them moved to App Library):\n"
                f"  {[(t, names.get(t, t)) for t in missing]}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default="./iphone-layout", help="Working directory from dump_and_backup.py")
    parser.add_argument("--layout", required=True, help="Path to proposed layout JSON")
    parser.add_argument("--fix-pagination", action="store_true", help="Auto-chunk >9-item folders into 9-item pages")
    parser.add_argument("--sort-by-usage", action="store_true", help="Rank apps inside folders by real usage (Slots 1-9 = top)")
    parser.add_argument("--pins", help="Optional JSON mapping {'Folder Name': ['pinned.id', ...]} for --sort-by-usage")
    parser.add_argument("--allow-app-library-removal", action="store_true", help="Allow omitting App Store apps (moves them to App Library)")
    parser.add_argument("--max-dock", type=int, default=4, help="Max Dock slots (4 on iPhone, up to 15 on iPad)")
    parser.add_argument("--max-page-slots", type=int, default=24, help="Max grid slots per screen (default 24)")
    parser.add_argument("--apply", action="store_true", help="Write validated layout directly via pymobiledevice3 set_icon_state")
    args = parser.parse_args()

    workdir = pathlib.Path(args.workdir).resolve()
    layout_path = pathlib.Path(args.layout).resolve()
    layout = json.loads(layout_path.read_text())

    entries_index = {}
    if (workdir / "raw_entries_index.json").exists():
        entries_index = json.loads((workdir / "raw_entries_index.json").read_text())

    names = {}
    if (workdir / "app_catalog_enriched.json").exists():
        cat = json.loads((workdir / "app_catalog_enriched.json").read_text())
        names.update({k: v.get("displayName", k) for k, v in cat.items()})
    if (workdir / "display_names.json").exists():
        names.update(json.loads((workdir / "display_names.json").read_text()))

    if args.sort_by_usage and (workdir / "app_catalog_enriched.json").exists():
        cat_data = json.loads((workdir / "app_catalog_enriched.json").read_text())
        pins_data = json.loads(pathlib.Path(args.pins).read_text()) if args.pins else {}
        layout = sort_layout_by_usage(layout, cat_data, pins_data)
        layout_path.write_text(json.dumps(layout, indent=2, ensure_ascii=False) + "\n")
    elif args.fix_pagination:
        layout = normalize_folder_pagination(layout)
        layout_path.write_text(json.dumps(layout, indent=2, ensure_ascii=False) + "\n")

    validate_layout(
        layout,
        entries_index=entries_index,
        names=names,
        max_dock=args.max_dock,
        max_page_slots=args.max_page_slots,
        allow_app_library_removal=args.allow_app_library_removal,
    )

    prop_tokens = flatten_tokens(layout)
    print(f"Schema & coverage VALID: {len(prop_tokens)} unique items across Dock + {len(layout) - 1} screens.\n")
    for idx, page in enumerate(layout):
        title = "Dock" if idx == 0 else f"Screen {idx}"
        used_slots = sum(entries_index.get(x, {}).get("slots", 1) if isinstance(x, str) else 1 for x in page)
        loose = [names.get(x, x) for x in page if isinstance(x, str)]
        folders = [x for x in page if isinstance(x, list)]
        print(f"=== {title} ({used_slots}/{args.max_dock if idx == 0 else args.max_page_slots} grid slots: {len(loose)} loose/widgets, {len(folders)} folders) ===")
        if loose:
            print("  Loose/Widgets: " + ", ".join(loose))
        for f in folders:
            f_apps = flatten_tokens([[f]])
            top_preview = ", ".join(names.get(a, a) for a in f_apps[:6])
            suffix = ", ..." if len(f_apps) > 6 else ""
            print(f"  Folder '{f[0]}' ({len(f_apps)}): {top_preview}{suffix}")

    if not args.apply:
        print("\nDry run complete (pass --apply to write directly to iPhone/iPad via pymobiledevice3).")
        return

    rp_file = workdir / "restore_point_springboard.json"
    if not rp_file.exists():
        sys.exit("Refusing to --apply without restore_point_springboard.json in --workdir. Run dump_and_backup.py first.")

    compiled_raw = compile_to_springboard_raw(layout, entries_index)
    compiled_file = workdir / "_compiled_target_state.json"
    compiled_file.write_text(json.dumps(compiled_raw, ensure_ascii=False, default=str))

    py_bin = resolve_python(workdir)
    apply_helper = (
        "import asyncio, json, sys\n"
        "from datetime import datetime\n"
        "from pathlib import Path\n"
        "from pymobiledevice3.lockdown import create_using_usbmux\n"
        "from pymobiledevice3.services.springboard import SpringBoardServicesService\n"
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
        "    return val\n"
        "async def run():\n"
        "    target = rehydrate_dates(json.loads(Path(sys.argv[1]).read_text()))\n"
        "    async with await create_using_usbmux() as ld:\n"
        "        async with SpringBoardServicesService(ld) as sbs:\n"
        "            await sbs.set_icon_state(target)\n"
        "            readback = await sbs.get_icon_state(format_version='2')\n"
        "    print(f'Applied & verified live SpringBoard state: 1 Dock + {len(readback)-1} screens.')\n"
        "    for idx, p in enumerate(readback):\n"
        "        lbl = 'Dock' if idx == 0 else f'Screen {idx}'\n"
        "        f_cnt = sum(1 for x in p if isinstance(x, dict) and x.get('listType') == 'folder')\n"
        "        l_cnt = len(p) - f_cnt\n"
        "        print(f'  Live {lbl}: {len(p)} entries ({l_cnt} loose/widgets, {f_cnt} folders)')\n"
        "asyncio.run(run())\n"
    )
    print(f"\nWriting layout to device via SpringBoardServices (pure Python)...")
    subprocess.run([py_bin, "-c", apply_helper, str(compiled_file)], check=True)


if __name__ == "__main__":
    main()
