#!/usr/bin/env python3
"""Turnkey cross-platform setup & USB connection check (pure Python via pymobiledevice3 — no Apple Configurator)."""

import argparse
import os
import pathlib
import platform
import shutil
import subprocess
import sys


def get_venv_python(workdir: pathlib.Path) -> pathlib.Path:
    if platform.system() == "Windows":
        return workdir / ".venv" / "Scripts" / "python.exe"
    return workdir / ".venv" / "bin" / "python3"


def find_python_with_pmd(workdir: pathlib.Path, auto_install: bool) -> str | None:
    # 1. Check workdir/.venv
    venv_py = get_venv_python(workdir)
    if venv_py.exists():
        chk = subprocess.run([str(venv_py), "-c", "import pymobiledevice3"], capture_output=True)
        if chk.returncode == 0:
            return str(venv_py)

    # 2. Check current interpreter
    chk_cur = subprocess.run([sys.executable, "-c", "import pymobiledevice3"], capture_output=True)
    if chk_cur.returncode == 0:
        return sys.executable

    # 3. Check system pymobiledevice3 executable's shebang python
    pmd_bin = shutil.which("pymobiledevice3")
    if pmd_bin:
        try:
            first_line = pathlib.Path(pmd_bin).read_text(errors="replace").splitlines()[0]
            if first_line.startswith("#!"):
                interp = first_line[2:].strip().split()[0]
                if pathlib.Path(interp).exists():
                    return interp
        except Exception:
            pass

    if not auto_install:
        return None

    print("Installing pymobiledevice3 into isolated virtual environment (<workdir>/.venv)...")
    venv_dir = workdir / ".venv"
    uv_bin = shutil.which("uv") or "/opt/homebrew/bin/uv"
    if pathlib.Path(uv_bin).exists():
        subprocess.run([uv_bin, "venv", "--clear", str(venv_dir)], check=True)
        subprocess.run([uv_bin, "pip", "install", "--python", str(venv_py), "pymobiledevice3"], check=True)
    else:
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(venv_dir)], check=True)
        subprocess.run([str(venv_py), "-m", "pip", "install", "--quiet", "--upgrade", "pip", "pymobiledevice3"], check=True)
    return str(venv_py)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default="./iphone-layout", help="Working directory for backups & local .venv")
    parser.add_argument("--bootstrap", action="store_true", help="Auto-install pymobiledevice3 into <workdir>/.venv if missing")
    args = parser.parse_args()

    workdir = pathlib.Path(args.workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    py_bin = find_python_with_pmd(workdir, auto_install=args.bootstrap)
    if not py_bin:
        print("[MISSING] pymobiledevice3 is not installed.")
        print("  -> Re-run with --bootstrap to install automatically into <workdir>/.venv.")
        sys.exit(2)

    print(f"[OK] pymobiledevice3 Python runtime ready: {py_bin}")
    (workdir / ".python_runtime").write_text(py_bin)

    # Probe USB iOS device via lockdown/usbmuxd
    probe_code = (
        "import asyncio, json\n"
        "from pymobiledevice3.lockdown import create_using_usbmux\n"
        "async def run():\n"
        "    async with await create_using_usbmux() as ld:\n"
        "        v = ld.all_values\n"
        "        print(json.dumps({\n"
        "            'name': v.get('DeviceName'),\n"
        "            'model': v.get('ProductType'),\n"
        "            'ios': v.get('ProductVersion'),\n"
        "            'udid': v.get('UniqueDeviceID'),\n"
        "        }))\n"
        "asyncio.run(run())\n"
    )
    proc = subprocess.run([py_bin, "-c", probe_code], capture_output=True, text=True)
    if proc.returncode != 0:
        print("[WAITING FOR USB] No paired iPhone or iPad detected over USB.")
        print("  -> Ask the user to: (1) plug in via USB cable, (2) unlock the screen, and (3) tap 'Trust' if prompted.")
        if platform.system() == "Windows":
            print("  -> Windows note: Ensure Apple Devices or iTunes is installed so the USB usbmuxd service is active.")
        elif platform.system() == "Linux":
            print("  -> Linux note: Ensure the 'usbmuxd' daemon is installed and running.")
        sys.exit(2)

    print(f"[OK] Connected iOS device: {proc.stdout.strip()}")
    sys.exit(0)


if __name__ == "__main__":
    main()
