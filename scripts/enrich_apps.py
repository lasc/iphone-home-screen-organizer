#!/usr/bin/env python3
"""Enrich iOS apps with on-device usage telemetry, disk footprint, and App Store descriptions (pure Python)."""

import argparse
import json
import pathlib
import platform
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from collections import defaultdict

APPLE_SYSTEM_APPS = {
    "com.apple.mobilephone": ("Utilities", "Apple Phone dialer, calls, and voicemail."),
    "com.apple.MobileSMS": ("Social Networking", "Apple Messages for iMessage and SMS/RCS texting."),
    "com.apple.mobilemail": ("Productivity", "Apple Mail email client."),
    "com.apple.mobilesafari": ("Utilities", "Apple Safari web browser."),
    "com.apple.mobileslideshow": ("Photo & Video", "Apple Photos library, albums, and iCloud Photos."),
    "com.apple.mobilecal": ("Productivity", "Apple Calendar for events and schedules."),
    "com.apple.camera": ("Photo & Video", "Apple Camera for photos and video capture."),
    "com.apple.Preferences": ("Utilities", "iOS Settings for device configuration."),
    "com.apple.AppStore": ("Utilities", "Apple App Store for downloading and updating iOS apps."),
    "com.apple.Health": ("Health & Fitness", "Apple Health dashboard for medical, fitness, and sensor metrics."),
    "com.apple.Passbook": ("Finance", "Apple Wallet for Apple Pay cards, passes, and tickets."),
    "com.apple.facetime": ("Social Networking", "Apple FaceTime video and audio calling."),
    "com.apple.mobilenotes": ("Productivity", "Apple Notes for quick notes, checklists, and sketches."),
    "com.apple.reminders": ("Productivity", "Apple Reminders task and to-do manager."),
    "com.apple.Maps": ("Navigation", "Apple Maps turn-by-turn navigation and transit directions."),
    "com.apple.Translate": ("Reference", "Apple Translate for text, voice, and camera translation."),
    "com.apple.tv": ("Entertainment", "Apple TV+ streaming and movie library."),
    "com.apple.iBooks": ("Books", "Apple Books e-book and audiobook reader."),
    "com.apple.podcasts": ("Entertainment", "Apple Podcasts player and directory."),
    "com.apple.measure": ("Utilities", "Apple AR Measure tape and level tool."),
    "com.apple.tips": ("Reference", "Apple Tips and iOS user guides."),
    "com.apple.VoiceMemos": ("Utilities", "Apple Voice Memos audio recorder."),
    "com.apple.store.Jolly": ("Shopping", "Apple Store app for buying Apple hardware and accessories."),
    "com.apple.journal": ("Lifestyle", "Apple Journal personal diary app."),
    "com.apple.supportapp": ("Utilities", "Apple Support for AppleCare, repairs, and troubleshooting."),
    "com.apple.games": ("Games", "Apple Games hub for Game Center and Apple Arcade."),
    "com.apple.Preview": ("Productivity", "Apple Preview for viewing and marking up PDFs and images."),
    "com.apple.Pages": ("Productivity", "Apple Pages word processor."),
    "com.apple.Keynote": ("Productivity", "Apple Keynote presentation builder."),
    "com.apple.Numbers": ("Productivity", "Apple Numbers spreadsheet app."),
    "com.apple.Music": ("Music", "Apple Music streaming and local music library."),
    "com.apple.weather": ("Weather", "Apple Weather forecasts, radar, and alerts."),
    "com.apple.mobiletimer": ("Utilities", "Apple Clock for alarms, world clock, timers, and stopwatch."),
    "com.apple.calculator": ("Utilities", "Apple Calculator and Math Notes."),
    "com.apple.compass": ("Navigation", "Apple Compass with heading, coordinates, and elevation."),
    "com.apple.stocks": ("Finance", "Apple Stocks market quotes and financial news."),
    "com.apple.findmy": ("Utilities", "Apple Find My for locating devices, AirTags, and family."),
    "com.apple.shortcuts": ("Productivity", "Apple Shortcuts automation and workflow builder."),
    "com.apple.DocumentsApp": ("Productivity", "Apple Files manager for iCloud Drive, local, and SMB storage."),
    "com.apple.Bridge": ("Utilities", "Apple Watch companion pairing and watch face manager."),
    "com.apple.Home": ("Lifestyle", "Apple HomeKit and Matter smart home controller."),
    "com.apple.Fitness": ("Health & Fitness", "Apple Fitness activity rings and workout history."),
    "com.apple.MobileAddressBook": ("Utilities", "Apple Contacts address book."),
    "com.apple.Passwords": ("Utilities", "Apple Passwords manager for passkeys, Wi-Fi, and 2FA codes."),
    "com.apple.freeform": ("Productivity", "Apple Freeform collaborative whiteboard."),
    "com.apple.GenerativePlaygroundApp": ("Graphics & Design", "Apple Image Playground generative AI image creator."),
    "com.apple.SiriApp": ("Utilities", "Siri voice assistant shortcut."),
    "com.apple.MobileStore": ("Entertainment", "Apple iTunes Store for music, movies, and ringtones."),
    "com.apple.Magnifier": ("Utilities", "Apple Magnifier camera zoom and accessibility reader."),
}

STOREFRONT_COUNTRY = {
    143441: "us", 143444: "gb", 143460: "au", 143461: "nz", 143455: "ca",
    143443: "de", 143442: "fr", 143462: "jp", 143465: "cn", 143469: "ru",
    143450: "it", 143454: "es", 143452: "nl", 143459: "ch", 143456: "se",
    143457: "no", 143458: "dk", 143447: "fi", 143449: "ie", 143467: "in",
    143464: "sg", 143463: "hk", 143470: "tw", 143466: "kr", 143503: "br",
    143468: "mx", 143478: "pl", 143480: "tr", 143472: "za", 143481: "ae",
}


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


def detect_countries(detected_storefronts: set[int], explicit_arg: str) -> list[str]:
    if explicit_arg and explicit_arg != "auto":
        return [c.strip().lower() for c in explicit_arg.split(",") if c.strip()]
    ordered = []
    for sf in detected_storefronts:
        cc = STOREFRONT_COUNTRY.get(sf)
        if cc and cc not in ordered:
            ordered.append(cc)
    if platform.system() == "Darwin":
        try:
            loc = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True).stdout.strip()
            if "_" in loc:
                cc = loc.split("_")[-1][:2].lower()
                if len(cc) == 2 and cc not in ordered:
                    ordered.append(cc)
        except Exception:
            pass
    for fallback in ["us", "gb"]:
        if fallback not in ordered:
            ordered.append(fallback)
    return ordered


def first_sentence(text: str) -> str:
    if not text:
        return ""
    s = re.sub(r"\s+", " ", text).strip()
    s = re.sub(r"^[\*\-•\s]+", "", s)
    parts = re.split(r"(?<=[.!?])\s+", s)
    out = parts[0] if parts else s
    if len(out) < 35 and len(parts) > 1:
        out = f"{out} {parts[1]}"
    if len(out) > 170:
        out = out[:167].rsplit(" ", 1)[0] + "..."
    return out


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default="./iphone-layout", help="Working directory from dump_and_backup.py")
    parser.add_argument("--countries", default="auto", help="App Store country codes (default: auto-detect)")
    parser.add_argument("--skip-usb", action="store_true", help="Reuse cached diag/ and pmd_apps_list.json without USB")
    args = parser.parse_args()

    workdir = pathlib.Path(args.workdir).resolve()
    diag_dir = workdir / "diag"
    diag_dir.mkdir(parents=True, exist_ok=True)
    py_bin = resolve_python(workdir)

    entries_index = json.loads((workdir / "raw_entries_index.json").read_text()) if (workdir / "raw_entries_index.json").exists() else {}
    display_names = json.loads((workdir / "display_names.json").read_text())

    pmd_apps_path = workdir / "pmd_apps_list.json"
    if not args.skip_usb:
        usb_helper = (
            "import asyncio, json, re, sys\n"
            "from pathlib import Path\n"
            "from pymobiledevice3.lockdown import create_using_usbmux\n"
            "from pymobiledevice3.services.crash_reports import CrashReportsManager\n"
            "from pymobiledevice3.services.installation_proxy import InstallationProxyService\n"
            "workdir = Path(sys.argv[1])\n"
            "diag = workdir / 'diag'\n"
            "async def run():\n"
            "    async with await create_using_usbmux() as ld:\n"
            "        print('Pulling xp_amp_app_usage_dnu usage logs...')\n"
            "        async with CrashReportsManager(ld) as crm:\n"
            "            for entry in await crm.ls(depth=1):\n"
            "                if 'xp_amp_app_usage' in entry:\n"
            "                    await crm.pull(str(diag), entry.lstrip('/'))\n"
            "        print('Calculating per-app disk & user-data sizes (~20-40s)...')\n"
            "        async with InstallationProxyService(ld) as ips:\n"
            "            apps = await ips.get_apps(application_type='User', calculate_sizes=True)\n"
            "        (workdir / 'pmd_apps_list.json').write_text(json.dumps(apps, ensure_ascii=False, default=str))\n"
            "asyncio.run(run())\n"
        )
        subprocess.run([py_bin, "-c", usb_helper, str(workdir)], check=False)

    pmd_apps = json.loads(pmd_apps_path.read_text()) if pmd_apps_path.exists() else {}

    item_ids = {}
    storefronts = set()
    usage = defaultdict(lambda: {"opens": 0, "fg_seconds": 0})
    seen_events = set()
    for log_path in sorted(diag_dir.glob("xp_amp_app_usage_dnu-*.ips")):
        lines = log_path.read_text(errors="replace").splitlines()
        if len(lines) < 2:
            continue
        for rec in json.loads(lines[1]):
            bid = rec.get("bundleId")
            iid = rec.get("itemId")
            sf = rec.get("storefront")
            if isinstance(sf, int):
                storefronts.add(sf)
            if bid and iid:
                item_ids[bid] = str(iid)
            if rec.get("eventType") == "launches":
                cid = rec.get("clientEventId")
                if cid and cid not in seen_events:
                    seen_events.add(cid)
                    usage[bid]["opens"] += rec.get("count", 0)
                    usage[bid]["fg_seconds"] += rec.get("foregroundDuration", 0)

    # Collect distinct base bundle IDs for App Store lookup
    third_party_bids = sorted({
        (entries_index.get(tok, {}).get("bundleId") or tok.split("#")[0])
        for tok in display_names
        if not tok.startswith("@widget:")
        and entries_index.get(tok, {}).get("kind") != "pinned"
        and (entries_index.get(tok, {}).get("bundleId") or tok.split("#")[0]) not in APPLE_SYSTEM_APPS
    })

    itunes_meta = {}
    countries = detect_countries(storefronts, args.countries)
    print(f"Querying App Store storefronts in order: {countries}")
    for country in countries:
        missing = [b for b in third_party_bids if b not in itunes_meta]
        if not missing:
            break
        with_id = [b for b in missing if b in item_ids]
        without_id = [b for b in missing if b not in item_ids]

        for i in range(0, len(with_id), 150):
            chunk = with_id[i : i + 150]
            ids_q = ",".join(item_ids[b] for b in chunk)
            try:
                res = fetch_json(f"https://itunes.apple.com/lookup?id={ids_q}&country={country}")
                for entry in res.get("results", []):
                    b = entry.get("bundleId")
                    if b and b not in itunes_meta:
                        itunes_meta[b] = entry
            except Exception as exc:
                print(f"Warning: iTunes ID lookup ({country}) failed: {exc}")

        for i in range(0, len(without_id), 100):
            chunk = without_id[i : i + 100]
            bids_q = ",".join(urllib.parse.quote(b) for b in chunk)
            try:
                res = fetch_json(f"https://itunes.apple.com/lookup?bundleId={bids_q}&country={country}")
                for entry in res.get("results", []):
                    b = entry.get("bundleId")
                    if b and b not in itunes_meta:
                        itunes_meta[b] = entry
            except Exception as exc:
                print(f"Warning: iTunes bundleId lookup ({country}) failed: {exc}")

    catalog = {}
    for tok, dname in display_names.items():
        info = entries_index.get(tok, {})
        base_bid = info.get("bundleId") or tok.split("#")[0]
        pmd = pmd_apps.get(base_bid, {})
        it = itunes_meta.get(base_bid, {})
        u = usage.get(base_bid, {"opens": 0, "fg_seconds": 0})

        if tok.startswith("@widget:"):
            genre, desc = "Widget", f"Home Screen {dname} (occupies {info.get('slots', 4)} grid slots)."
        elif base_bid in APPLE_SYSTEM_APPS:
            genre, desc = APPLE_SYSTEM_APPS[base_bid]
        elif info.get("kind") == "pinned":
            genre, desc = "Web Clip / Pinned", f"Pinned Home Screen Web Clip or Shortcut ('{dname}')."
        else:
            genre = it.get("primaryGenreName") or "Unknown"
            desc = first_sentence(it.get("description", ""))
            if not desc:
                perm_hints = [str(v) for k, v in pmd.items() if k.endswith("UsageDescription") and isinstance(v, str) and v.strip()]
                itn = pmd.get("CFBundleName") or dname
                desc = f"{itn}." + (f" ({first_sentence(perm_hints[0])})" if perm_hints else "")

        catalog[tok] = {
            "token": tok,
            "bundleId": base_bid,
            "displayName": dname,
            "itunesName": it.get("trackName") or pmd.get("CFBundleName") or dname,
            "primaryGenre": genre,
            "genres": it.get("genres") or ([genre] if genre != "Unknown" else []),
            "briefDescription": desc,
            "opens_logged": u["opens"],
            "foreground_seconds_logged": u["fg_seconds"],
            "user_data_mb": round((pmd.get("DynamicDiskUsage") or 0) / (1024 * 1024), 1),
            "app_size_mb": round((pmd.get("StaticDiskUsage") or 0) / (1024 * 1024), 1),
            "slots": info.get("slots", 1),
            "pinned": info.get("pinned", False),
        }

    (workdir / "app_catalog_enriched.json").write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n")

    layout_file = workdir / "current_layout.json"
    if not layout_file.exists():
        layout_file = workdir / "live_layout_resolved.json"
    layout = json.loads(layout_file.read_text())

    md = ["# Current Home Screen Layout & Enriched App Catalog\n"]
    for idx, page in enumerate(layout):
        title = "Dock" if idx == 0 else f"Screen {idx}"
        md.append(f"## {title}\n")
        for slot in page:
            if isinstance(slot, str):
                c = catalog.get(slot, {"displayName": slot, "primaryGenre": "Unknown", "opens_logged": 0, "user_data_mb": 0, "briefDescription": ""})
                md.append(f"- **{c['displayName']}** [`{slot}`] (*{c['primaryGenre']}*, {c['opens_logged']} opens, {c['user_data_mb']} MB) — {c['briefDescription']}")
            elif isinstance(slot, list) and slot:
                fname = slot[0]
                apps = [a for s in slot[1:] for a in (s if isinstance(s, list) else [s])]
                md.append(f"- **Folder: `{fname}`** ({len(apps)} items)")
                for a in apps:
                    c = catalog.get(a, {"displayName": a, "primaryGenre": "Unknown", "opens_logged": 0, "user_data_mb": 0, "briefDescription": ""})
                    md.append(f"  - **{c['displayName']}** [`{a}`] (*{c['primaryGenre']}*, {c['opens_logged']} opens, {c['user_data_mb']} MB) — {c['briefDescription']}")
        md.append("")

    (workdir / "current_layout_readable.md").write_text("\n".join(md) + "\n")
    print(f"Enriched {len(catalog)} items ({len(itunes_meta)} matched via App Store).")
    print(f"Saved:\n  {workdir / 'app_catalog_enriched.json'}\n  {workdir / 'current_layout_readable.md'}")


if __name__ == "__main__":
    main()
