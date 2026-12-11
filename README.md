# iPhone Home Screen Organizer — AI Agent Skill

Let your AI coding agent (**Antigravity**, **Claude Code**, **Cursor**, **Codex**, etc.) clean up, sort, and organize your iPhone or iPad Home Screen over USB using **100% pure Python (`pymobiledevice3`)** — **no Apple Configurator, no Xcode, no jailbreak, no MDM, and no device wipe/supervision required**, while **preserving all your Home Screen widgets and Smart Stacks**.

Works on **macOS**, **Windows**, and **Linux**.

## Quick Install

```bash
npx skills add lasc/iphone-home-screen-organizer -g
```

Or copy manually into `~/.agents/skills/` (or `~/.gemini/config/skills/`):
```bash
cp -R iphone-home-screen-organizer ~/.agents/skills/iphone-home-screen-organizer
```

Then just tell your agent: **"Organize my iPhone Home Screen"**.

## How It Works

1. **Zero-Install Bootstrap (`setup_check.py`):** Automatically creates an isolated `.venv` with `pymobiledevice3` and verifies your USB connection — no external Mac App Store tools needed.
2. **Widget-Preserving Restore Point (`dump_and_backup.py`):** Snapshots your raw SpringBoard layout (apps, folders, widgets, Smart Stacks, and Safari Web Clips), locks it read-only (`chmod 444`), and creates a 1-second rollback script (`restore_original.py`).
3. **Usage & Description Intelligence (`enrich_apps.py`):** Auto-detects your App Store country to fetch brief descriptions for every app, and pulls on-device usage telemetry (`xp_amp_app_usage_dnu` launch counts/minutes + user-data footprint) so cryptically named apps land in the right folder and your most-used apps sit on Page 1 of every folder.
4. **Interactive Layout Presets:** Lets you choose *2-Screen Daily Hub*, *Minimalist Widget-Friendly*, *Keep Screen 1 & Clean Screen 2+*, or *Usage-First Declutter*, showing a full preview before touching your phone.
5. **1-Second Verified Apply (`validate_and_apply.py`):** Enforces widget-aware 24-slot page math and 1-to-1 item coverage, writes directly to SpringBoard in ~2 seconds, and verifies the live read-back.

## Requirements

- **Python 3.10+** and a **USB cable** connected to an unlocked iPhone or iPad (*Trust This Computer* accepted)
  - *macOS:* Works out of the box (uses built-in `usbmuxd`).
  - *Windows:* Install *Apple Devices* or *iTunes* so the Apple USB driver is active.
  - *Linux:* Ensure `usbmuxd` is installed and running.

## Package Structure

```text
iphone-home-screen-organizer/
├── SKILL.md                     # Conversational 5-phase agent workflow
├── README.md                    # End-user install & overview
├── references/
│   └── REFERENCE.md             # SpringBoard setIconState protocol, NSDate & widget math
└── scripts/
    ├── setup_check.py           # Cross-platform .venv bootstrap & USB check
    ├── dump_and_backup.py       # Raw SpringBoard backup, widget tokens & restore_original.py
    ├── enrich_apps.py           # Auto-country App Store descriptions + usage telemetry
    └── validate_and_apply.py    # Widget-aware validator, usage sorter & set_icon_state writer
```

## License

GNU General Public License v3.0 (GPL-3.0) — see [LICENSE](LICENSE).
