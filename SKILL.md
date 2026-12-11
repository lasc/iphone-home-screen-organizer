---
name: iphone-home-screen-organizer
description: >-
  Organizes, cleans up, backs up, and restores any iPhone or iPad Home Screen layout
  (apps, folders, widgets, Smart Stacks, pages, Dock, web clips) over USB using pure
  Python (pymobiledevice3) without Apple Configurator, jailbreak, MDM, or device
  supervision, enriched with app usage stats and App Store descriptions. Use when a
  user wants to rearrange, sort, folderize, declutter, back up, or restore apps on
  their iPhone or iPad Home Screen from macOS, Windows, or Linux.
---

# iPhone Home Screen Organizer

Guide any iPhone or iPad user through backing up, analyzing, and reorganizing their **unsupervised** Home Screen over USB using **pure Python (`pymobiledevice3`)** — **no Apple Configurator, no jailbreak, no MDM, and no wipe required**, while **preserving existing Home Screen widgets and Smart Stacks**.

> **Path note:** Resolve `scripts/...` relative to **this `SKILL.md` directory** (`<skill-dir>`), and store user data in a separate `--workdir` (e.g. `./iphone-layout`), never inside `<skill-dir>`.

## Guided User Flow

Walk the user through these 5 phases conversationally:

### Phase 1 — Zero-Install Setup & USB Check
Auto-bootstrap `pymobiledevice3` into `./iphone-layout/.venv` (if not already installed) and check USB pairing:
```bash
python3 <skill-dir>/scripts/setup_check.py --workdir ./iphone-layout --bootstrap
```
- Requires only **Python 3.10+** and a **USB cable** (works on macOS out of the box; Windows needs Apple Devices/iTunes USB driver; Linux needs `usbmuxd`).
- If no device is detected, ask the user to plug in via **USB**, unlock the screen, and tap **Trust**.

### Phase 2 — Immutable Widget-Preserving Backup
Dump the live SpringBoard state (`formatVersion="2"`), lock a read-only (`chmod 444`) restore point, and create `./iphone-layout/restore_original.py` (and `restore_original.sh`):
```bash
python3 <skill-dir>/scripts/dump_and_backup.py --workdir ./iphone-layout
```
- Existing **widgets & Smart Stacks** are captured as `@widget:0`, `@widget:1`, ... tokens (`small`=4, `medium`=8, `large`=16 grid slots) and preserved automatically!

### Phase 3 — Automatic App Discovery (Usage + Descriptions)
Pull on-device usage telemetry (`xp_amp_app_usage_dnu` opens & foreground seconds), per-app user-data size (`DynamicDiskUsage`), and official App Store descriptions (auto-detects the user's App Store country):
```bash
python3 <skill-dir>/scripts/enrich_apps.py --workdir ./iphone-layout
```
- Read `./iphone-layout/current_layout_readable.md` and `./iphone-layout/app_catalog_enriched.json` so every app is categorized by its real description rather than guessing from cryptic names.

### Phase 4 — Ask the User Their Preferred Layout Style
Summarize their current pages, folders, widgets, top-used apps, and untouched `0-open` apps, then offer clear presets:
1. **2-Screen Daily Hub (Recommended):** Keep existing Screen 1 widgets + top daily apps loose + core daily folders on Screen 1; pack all secondary category folders cleanly onto Screen 2 (eliminating half-empty trailing pages).
2. **Minimalist Screen 1 + Folder Screens:** Keep widgets + 8–12 essential loose icons on Screen 1; clean category folders on Screens 2–3.
3. **Keep Screen 1, Clean Screen 2+:** Leave Dock & Screen 1 muscle memory untouched; merge duplicate folders and file loose apps on Pages 2+.
4. **Usage-First Declutter:** Rank every folder's first page (Slots 1–9) by real usage and group `0-open / ~0 MB` apps into an `Unused / Review` folder (or move them to App Library with `--allow-app-library-removal`).
- Also confirm: **keep Dock as-is?** and **any specific must-have apps or work folder on Screen 1?**

### Phase 5 — Preview, Validate & Apply
1. Build `./iphone-layout/proposed_layout.json` starting from `./iphone-layout/current_layout.json` tokens (keep all `@widget:N` tokens and pinned Web Clips; iPhone screen capacity = **24 grid slots**, folders = **9 items/page**).
2. Run dry-run validation + automatic usage sorting inside folders:
   ```bash
   python3 <skill-dir>/scripts/validate_and_apply.py \
     --workdir ./iphone-layout \
     --layout ./iphone-layout/proposed_layout.json \
     --fix-pagination --sort-by-usage
   ```
3. **Present the readable Screen & Folder preview and wait for user approval** before writing.
4. Once approved, write and verify live (~2 seconds):
   ```bash
   python3 <skill-dir>/scripts/validate_and_apply.py \
     --workdir ./iphone-layout \
     --layout ./iphone-layout/proposed_layout.json --apply
   ```
5. Remind the user they can tweak anything iteratively or undo in 1 second via `python3 ./iphone-layout/restore_original.py`.

## Deep Technical Reference
See [references/REFERENCE.md](references/REFERENCE.md) for SpringBoard `setIconState` plist invariants, `iconModDate` `NSDate` rehydration, widget grid slot math, and optional 14-day `sysdiagnose` (`CurrentPowerlog.PLSQL`) usage extraction.
