#!/usr/bin/env python3
"""
Patch OpenCode Desktop app.asar to neutralize client-side Free Limit lockout (OpenCode 2.3+ & 2.4+).

Preserves exact byte lengths so asar archive offsets and headers remain 100% valid.
Supports OpenCode 2.3.0, 2.3.1, 2.3.2, 2.4.0, and 2.4.2 minifier variants.
"""

import os
import sys
import shutil

ASAR_PATH = "/opt/OpenCode/resources/app.asar"
BACKUP_PATH = ASAR_PATH + ".backup-orig"
VERSION_PATH = "/opt/OpenCode/resources/opencode-cli.version"

def main():
    if not os.path.exists(ASAR_PATH):
        print(f"Error: {ASAR_PATH} not found.")
        sys.exit(1)

    if os.geteuid() != 0:
        print("Error: This script must be run with sudo/root privileges to modify app.asar.")
        print(f"Usage: sudo {sys.argv[0]}")
        sys.exit(1)

    # 1. Ensure versioned and original backups exist
    version_str = "unknown"
    if os.path.exists(VERSION_PATH):
        try:
            with open(VERSION_PATH, "r") as vf:
                version_str = vf.read().strip()
        except Exception:
            pass

    version_backup = f"{ASAR_PATH}.backup-{version_str}"
    if not os.path.exists(version_backup):
        print(f"Creating versioned backup: {version_backup}")
        shutil.copyfile(ASAR_PATH, version_backup)

    if not os.path.exists(BACKUP_PATH):
        print(f"Creating initial backup: {BACKUP_PATH}")
        shutil.copyfile(ASAR_PATH, BACKUP_PATH)

    with open(ASAR_PATH, "rb") as f:
        data = f.read()

    orig_len = len(data)

    # Target 1: Make freeLimit.active() always return false
    # Original: return!e()&&t!==null&&t>i() (27 bytes)
    # Patched:  return !1 &&t!==null&&t>i() (27 bytes)
    t1_old = b"return!e()&&t!==null&&t>i()"
    t1_new = b"return !1 &&t!==null&&t>i()"

    # Target 2: Neutralize resetAt state setter
    # Original: e.data.error.type===`provider.free-limit`&&r(`resetAt` (55 bytes)
    # Patched:  e.data.error.type===`provider.free-xxxxx`&&r(`resetAt` (55 bytes)
    t2_old = b"e.data.error.type===`provider.free-limit`&&r(`resetAt`"
    t2_new = b"e.data.error.type===`provider.free-xxxxx`&&r(`resetAt`"

    # Target 3: Neutralize upsell modal dialog trigger (supports v2.3.1, v2.3.2, v2.4.0, and v2.4.2 minifier variants)
    # v2.3.2:                  if(t.type===`provider.free-limit`)return m(p,e); (47 bytes)
    # v2.3.1 / v2.4.0 / v2.4.2: if(t.type===`provider.free-limit`)return h(m,e); (47 bytes)
    t3_variants = [
        (b"if(t.type===`provider.free-limit`)return m(p,e);", b"if(t.type===`provider.free-xxxxx`)return m(p,e);"),  # v2.3.2
        (b"if(t.type===`provider.free-limit`)return h(m,e);", b"if(t.type===`provider.free-xxxxx`)return h(m,e);"),  # v2.3.1, v2.4.0, v2.4.2
    ]

    # Check if already patched
    t3_already_patched = any(data.count(patched) == 1 for _, patched in t3_variants)
    if data.count(t1_new) == 1 and data.count(t2_new) == 1 and t3_already_patched:
        print("OpenCode app.asar is already patched!")
        sys.exit(0)

    assert data.count(t1_old) == 1, "Target 1 not found or ambiguous"
    assert data.count(t2_old) == 1, "Target 2 not found or ambiguous"

    matched_t3 = None
    for old, new in t3_variants:
        if data.count(old) == 1:
            matched_t3 = (old, new)
            break
    assert matched_t3 is not None, "Target 3 not found or ambiguous (none of the minifier variants matched)"

    data = data.replace(t1_old, t1_new)
    data = data.replace(t2_old, t2_new)
    data = data.replace(matched_t3[0], matched_t3[1])

    assert len(data) == orig_len, f"Integrity error: size altered (expected {orig_len}, got {len(data)})"

    with open(ASAR_PATH, "wb") as f:
        f.write(data)

    print("Success: OpenCode app.asar successfully patched!")
    print(f"Target 3 variant matched: {matched_t3[0].decode('latin1')} -> {matched_t3[1].decode('latin1')}")
    print("Restart OpenCode Desktop or press Ctrl+R to reload.")

if __name__ == "__main__":
    main()
