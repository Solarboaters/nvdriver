#!/usr/bin/env python3
"""Compile the production hwmon adapter against real n/y/m kernel headers.

Example (build only; never loads a module):
  python3 tests/kernel-module-gate/test_hwmon_config.py \
    --disabled /path/to/cloud-headers --builtin /path/to/generic-headers \
    --modular /path/to/modular-headers --cc gcc-14

The three trees must be prepared for external module builds. This checks the
adapter object, not hardware telemetry or the complete linked driver.
"""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRY_POINTS = {
    "nv_rs_hwmon_register", "nv_rs_hwmon_unregister", "nv_rs_hwmon_update",
    "nv_rs_hwmon_update_sample", "nv_rs_hwmon_mark_polled", "nv_rs_hwmon_set_limits",
}
HWMON_IMPORTS = {"hwmon_device_register_with_info", "hwmon_device_unregister"}


def run(command, cwd=None):
    result = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{command!r} exited {result.returncode}:\n{result.stdout}")
    return result.stdout


def check_config(headers, state):
    """Reject mislabeled or inconsistently prepared header trees."""
    config = (headers / ".config").read_text().splitlines()
    auto = (headers / "include/generated/autoconf.h").read_text().splitlines()
    expected = {"n": "# CONFIG_HWMON is not set", "y": "CONFIG_HWMON=y",
                "m": "CONFIG_HWMON=m"}[state]
    if expected not in config:
        raise AssertionError(f"{headers}: expected {expected}")
    defines = {line for line in auto if line.startswith("#define CONFIG_HWMON ")
               or line.startswith("#define CONFIG_HWMON_MODULE ")}
    wanted = {"n": set(), "y": {"#define CONFIG_HWMON 1"},
              "m": {"#define CONFIG_HWMON_MODULE 1"}}[state]
    if defines != wanted:
        raise AssertionError(f"{headers}: generated config disagrees: {defines}")


def check_adapter(headers, state, cc, nm):
    headers = headers.resolve()
    check_config(headers, state)
    with tempfile.TemporaryDirectory(prefix="nvdriver-hwmon-") as directory:
        work = Path(directory)
        for name in ("hwmon_adapter.c", "hwmon_adapter.h"):
            shutil.copyfile(ROOT / "kernel-open/nvidia" / name, work / name)
        (work / "Kbuild").write_text("obj-m := hwmon_adapter.o\n")
        command = ["make", "-C", str(headers), f"M={work}", f"CC={cc}",
                   "hwmon_adapter.o"]
        build_log = run(command)
        obj = str(work / "hwmon_adapter.o")
        defined = {line.split()[-1] for line in run([nm, "--defined-only", obj]).splitlines()
                   if line.split()}
        undefined = {line.split()[-1] for line in run([nm, "--undefined-only", obj]).splitlines()
                     if line.split()}
        missing = ENTRY_POINTS - defined
        if missing:
            raise AssertionError(f"CONFIG_HWMON={state}: missing entry points {sorted(missing)}")
        imports = {name for name in undefined if name.startswith("hwmon_")}
        wanted = set() if state == "n" else HWMON_IMPORTS
        if imports != wanted:
            raise AssertionError(f"CONFIG_HWMON={state}: hwmon imports {sorted(imports)}, "
                                 f"expected {sorted(wanted)}")
        return {"state": state, "headers": str(headers), "command": command,
                "hwmon_imports": sorted(imports), "entry_points": sorted(ENTRY_POINTS),
                "build_log": build_log}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("disabled", "builtin", "modular"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--nm", default="nm")
    args = parser.parse_args()
    results = [check_adapter(headers, state, args.cc, args.nm)
               for headers, state in ((args.disabled, "n"), (args.builtin, "y"),
                                      (args.modular, "m"))]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
