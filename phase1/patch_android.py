#!/usr/bin/env python3
"""Patch a Fleasion checkout so libfleasion's keyscan builds for Android (Termux)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def replace_all(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        if new in text:
            print(f"already patched: {path.name}")
            return
        raise SystemExit(f"pattern not found in {path}: {old!r}")
    count = text.count(old)
    path.write_text(text.replace(old, new), encoding="utf-8")
    print(f"patched {path.name} ({count} occurrence(s))")


def main() -> None:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / "Fleasion").expanduser().resolve()
    lib = repo / "libfleasion"
    if not lib.is_dir():
        raise SystemExit(f"libfleasion not found under {repo}")

    linux_or_android = '#[cfg(any(target_os = "linux", target_os = "android"))]'
    replace_all(
        lib / "Cargo.toml",
        """[target.'cfg(target_os = "linux")'.dependencies]""",
        """[target.'cfg(any(target_os = "linux", target_os = "android"))'.dependencies]""",
    )
    replace_all(lib / "src/keyscan/memory.rs", '#[cfg(target_os = "linux")]', linux_or_android)
    replace_all(
        lib / "src/keyscan/mod.rs",
        '#[cfg(target_os = "linux")]\npub use memory::ProcMemory;',
        linux_or_android + "\npub use memory::ProcMemory;",
    )

    bin_dir = lib / "src/bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    repo_root = Path(__file__).resolve().parent.parent
    bins = [
        (repo_root / "phase1" / "scan_android.rs", bin_dir / "scan_android.rs"),
        (repo_root / "phase2" / "splice_probe.rs", bin_dir / "splice_probe.rs"),
    ]
    for source, target in bins:
        if source.is_file():
            shutil.copy2(source, target)
            print(f"installed {target}")
    print(f"next: cd {lib} && cargo build --release --bin scan_android --bin splice_probe")


if __name__ == "__main__":
    main()
