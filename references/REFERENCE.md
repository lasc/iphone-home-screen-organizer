# Technical Reference — Pure-Python SpringBoard Home Screen Protocol

## 1. How Pure-Python `pymobiledevice3` Works Without Apple Configurator

- Connects over standard USB `usbmuxd` → `lockdownd` → `com.apple.springboardservices` (`SpringBoardServicesService` in `pymobiledevice3`) — **no Apple Configurator (`cfgutil`), no Xcode, no MDM profile, and no Supervision required**.
- Works across **macOS** (built-in `usbmuxd`), **Windows** (with Apple Devices / iTunes USB driver), and **Linux** (`usbmuxd` daemon).
- Unlike `cfgutil set-icon-layout` (which drops Home Screen widgets and takes ~30 seconds via AirTraffic), direct `SpringBoardServicesService.set_icon_state(state)` completes in **~1–2 seconds** and **preserves Home Screen widgets, Smart Stacks, and Web Clips** when raw node dictionaries and plist date types are preserved.

---

## 2. Critical `SpringBoardServices` (`formatVersion="2"`) Invariants

`await sbs.get_icon_state(format_version="2")` returns `[dock_list, page1_list, page2_list, ...]`, where every element is a dictionary:

### A. `iconModDate` Must Be Rehydrated to `datetime` (`NSDate`)
- `get_icon_state` returns Python `datetime.datetime` objects for `"iconModDate"` inside app/web-clip dictionaries.
- When backed up to JSON (`default=str`), `iconModDate` becomes an ISO-8601 string (`"2026-12-09T18:17:43.647705"`).
- **Critical rule:** Before passing `state` to `await sbs.set_icon_state(state)` (which serializes to binary plist via `plistlib`), every `"iconModDate"` string **must** be parsed back via `datetime.fromisoformat(...)` so `plistlib` writes a plist `<date>` (`NSDate`) rather than `<string>`. Both `validate_and_apply.py` and `restore_original.py` handle this automatically.

### B. Preserving Raw Dictionaries (`raw_entries_index.json`)
Never synthesize bare string entries when writing to modern iOS (iOS 17–27+). Instead, reuse each item's exact raw `dict` captured during `dump_and_backup.py`:
1. **Widgets & Smart Stacks (`@widget:0`, `@widget:1`, ...):**
   - Identified by `iconType == "widget"`, `elementType == "widget"`, or `iconType == "custom"` with non-empty `"elements"`.
   - Grid slot consumption on a 24-slot (6×4) iPhone screen:
     - `"small"` (2×2) = **4 slots**
     - `"medium"` (4×2) = **8 slots**
     - `"large"` / `"extraLarge"` (4×4) = **16 slots**
   - Widgets cannot be placed inside the Dock or inside folders, and cannot be moved to the App Library.
2. **Pinned Icons (Safari Web Clips, Shortcuts, App Clips, Duplicate App Icons):**
   - Entries without a `bundleIdentifier` (only a 32-hex `displayIdentifier` + `webClipURL`), or secondary copies of an app with a UUID `displayIdentifier`.
   - Cannot live in the App Library — `validate_and_apply.py` enforces that all pinned items remain in the layout.
3. **Folders:**
   - Must be formatted as:
     ```json
     {
       "displayName": "Folder Name",
       "listType": "folder",
       "iconLists": [
         [ /* up to 9 raw app/clip dicts on folder page 1 */ ],
         [ /* up to 9 raw app/clip dicts on folder page 2 */ ]
       ]
     }
     ```
   - Never include empty folders (`"iconLists": []`) or empty folder pages (`[]`).

---

## 3. Editable Layout JSON Format (`current_layout.json` / `proposed_layout.json`)

For easy editing by agents and scripts, `dump_and_backup.py` projects the raw SpringBoard tree into a compact token array `[dock, screen1, screen2, ...]`:

```json
[
  [
    "com.apple.mobilephone",
    ["Messages", "com.apple.MobileSMS", "net.whatsapp.WhatsApp"],
    "com.apple.mobilemail",
    "com.apple.mobilesafari"
  ],
  [
    "@widget:0",
    "com.apple.camera",
    "com.apple.mobileslideshow",
    "com.apple.Preferences",
    [
      "Shopping",
      ["com.amazon.Amazon", "E8E7901073C04A189361985FBC22EE87"]
    ]
  ]
]
```

`validate_and_apply.py` validates grid slot budgets (`sum(widget_slots) + icons_and_folders <= 24`), ensures zero missing widgets/pinned clips and zero duplicates, sorts folder contents by usage (`--sort-by-usage`), compiles back to native SpringBoard dicts with `datetime` `iconModDate`s, writes via `set_icon_state`, and verifies with an immediate post-write `get_icon_state` read-back.

---

## 4. App Usage Telemetry Sources

1. **`xp_amp_app_usage_dnu-*.ips` (~1s over USB via `CrashReportsManager`, built into `enrich_apps.py`):**
   - Provides `eventType: "launches"` (`bundleId`, `count`, `foregroundDuration` seconds), `itemId` (numeric App Store ID), and `storefront` (auto-detects the user's App Store country).
2. **`DynamicDiskUsage` (~20–40s over USB via `InstallationProxyService`, built into `enrich_apps.py`):**
   - Per-app user-data + cache size in MB (`user_data_mb`), distinguishing heavily used apps from untouched `0 MB` installs.
3. **Optional 14-day `sysdiagnose` (`CurrentPowerlog.PLSQL`):**
   - User holds **Vol Up + Vol Down + Side Button** for ~1.5s until vibration (~4 min to generate), then pull via `pymobiledevice3 crash sysdiagnose ./sysdiagnose.tar.gz` and query `CurrentPowerlog.PLSQL`.
