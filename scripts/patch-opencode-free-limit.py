#!/usr/bin/env python3
"""
Patch OpenCode Desktop app.asar to neutralize client-side Free Limit lockout (OpenCode 2.3+ & 2.4+).

Preserves exact byte lengths so asar archive offsets and headers remain 100% valid.
Supports OpenCode 2.3.0, 2.3.1, 2.3.2, 2.4.0, 2.4.2, and 2.4.3 minifier variants.
"""

import argparse
import os
import shutil
import sys

ASAR_PATH = "/opt/OpenCode/resources/app.asar"
BACKUP_PATH = ASAR_PATH + ".backup-orig"
VERSION_PATH = "/opt/OpenCode/resources/opencode-cli.version"

# Target 1: Make freeLimit.active() always return false
# Original: return!e()&&t!==null&&t>i() (27 bytes)
# Patched:  return !1 &&t!==null&&t>i() (27 bytes)
T1_OLD = b"return!e()&&t!==null&&t>i()"
T1_NEW = b"return !1 &&t!==null&&t>i()"

# Target 2: Neutralize resetAt state setter
# Original: e.data.error.type===`provider.free-limit`&&r(`resetAt` (55 bytes)
# Patched:  e.data.error.type===`provider.free-xxxxx`&&r(`resetAt` (55 bytes)
T2_OLD = b"e.data.error.type===`provider.free-limit`&&r(`resetAt`"
T2_NEW = b"e.data.error.type===`provider.free-xxxxx`&&r(`resetAt`"

# Target 3: Neutralize upsell modal dialog trigger (supports v2.3.1, v2.3.2, v2.4.0, v2.4.2, and v2.4.3 minifier variants)
# v2.3.2 / v2.4.3:         if(t.type===`provider.free-limit`)return m(p,e); (47 bytes)
# v2.3.1 / v2.4.0 / v2.4.2: if(t.type===`provider.free-limit`)return h(m,e); (47 bytes)
T3_VARIANTS = [
    (b"if(t.type===`provider.free-limit`)return m(p,e);", b"if(t.type===`provider.free-xxxxx`)return m(p,e);"),  # v2.3.2, v2.4.3
    (b"if(t.type===`provider.free-limit`)return h(m,e);", b"if(t.type===`provider.free-xxxxx`)return h(m,e);"),  # v2.3.1, v2.4.0, v2.4.2
]


def read_opencode_version() -> str:
    """Return the installed OpenCode version string or 'unknown' if unavailable."""
    if not os.path.exists(VERSION_PATH):
        return "unknown"
    try:
        with open(VERSION_PATH, "r", encoding="utf-8") as vf:
            return vf.read().strip() or "unknown"
    except Exception:
        return "unknown"


def analyze_asar(data: bytes):
    """Inspect app.asar bytes and return patch state and matched Target 3 variant."""
    matched_patched_t3 = [pair for pair in T3_VARIANTS if data.count(pair[1]) == 1]
    if data.count(T1_NEW) == 1 and data.count(T2_NEW) == 1 and len(matched_patched_t3) == 1:
        return "patched", matched_patched_t3[0]

    t1_ok = data.count(T1_OLD) == 1
    t2_ok = data.count(T2_OLD) == 1
    matched_t3 = [pair for pair in T3_VARIANTS if data.count(pair[0]) == 1]
    if t1_ok and t2_ok and len(matched_t3) == 1:
        return "patchable", matched_t3[0]

    return "incompatible", None


def ensure_backups(version_str: str) -> None:
    """Create versioned and initial backups of app.asar if they do not exist."""
    version_backup = f"{ASAR_PATH}.backup-{version_str}"
    if not os.path.exists(version_backup):
        print(f"Creating versioned backup: {version_backup}")
        shutil.copyfile(ASAR_PATH, version_backup)

    if not os.path.exists(BACKUP_PATH):
        print(f"Creating initial backup: {BACKUP_PATH}")
        shutil.copyfile(ASAR_PATH, BACKUP_PATH)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check or patch OpenCode Desktop app.asar to disable client-side Free Limit lockout."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read-only check to verify whether app.asar is patchable or already patched (no sudo required).",
    )
    args = parser.parse_args()

    if not os.path.exists(ASAR_PATH):
        print(f"Error: {ASAR_PATH} not found.")
        sys.exit(1)

    version_str = read_opencode_version()

    if not args.check and os.geteuid() != 0:
        print("Error: This script must be run with sudo/root privileges to modify app.asar.")
        print(f"Usage: sudo {sys.argv[0]} [--check]")
        sys.exit(1)

    with open(ASAR_PATH, "rb") as f:
        data = f.read()

    orig_len = len(data)
    state, variant = analyze_asar(data)

    if args.check:
        print(f"OpenCode version: {version_str} ({orig_len} bytes)")
        if state == "patched":
            print("Status: ALREADY PATCHED")
            print(f"Target 3 variant active: {variant[1].decode('latin1')}")
            sys.exit(0)
        if state == "patchable":
            print("Status: PATCHABLE (unpatched, all targets matched uniquely)")
            print(f"Target 3 variant matched: {variant[0].decode('latin1')}")
            sys.exit(0)
        print("Status: INCOMPATIBLE (targets missing or ambiguous)")
        print(f"  Target 1 (old/new): {data.count(T1_OLD)} / {data.count(T1_NEW)}")
        print(f"  Target 2 (old/new): {data.count(T2_OLD)} / {data.count(T2_NEW)}")
        for old, new in T3_VARIANTS:
            print(f"  Target 3 ({old.decode('latin1')}): old={data.count(old)}, new={data.count(new)}")
        sys.exit(1)

    ensure_backups(version_str)

    if state == "patched":
        print("OpenCode app.asar is already patched!")
        sys.exit(0)

    assert data.count(T1_OLD) == 1, "Target 1 not found or ambiguous"
    assert data.count(T2_OLD) == 1, "Target 2 not found or ambiguous"
    assert state == "patchable" and variant is not None, (
        "Target 3 not found or ambiguous (none of the minifier variants matched)"
    )

    assert len(T1_OLD) == len(T1_NEW), "Target 1 replacement length mismatch"
    assert len(T2_OLD) == len(T2_NEW), "Target 2 replacement length mismatch"
    assert len(variant[0]) == len(variant[1]), "Target 3 replacement length mismatch"

    data = data.replace(T1_OLD, T1_NEW)
    data = data.replace(T2_OLD, T2_NEW)
    data = data.replace(variant[0], variant[1])

    assert len(data) == orig_len, f"Integrity error: size altered (expected {orig_len}, got {len(data)})"

    with open(ASAR_PATH, "wb") as f:
        f.write(data)

    print("Success: OpenCode app.asar successfully patched!")
    print(f"Target 3 variant matched: {variant[0].decode('latin1')} -> {variant[1].decode('latin1')}")
    print("Restart OpenCode Desktop or press Ctrl+R to reload.")


if __name__ == "__main__":
    main()
