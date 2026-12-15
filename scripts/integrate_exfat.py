#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Integrate pinned namjaejeon/linux-exfat-oot (4.1~5.15 branch) as built-in (=y) exFAT driver for Linux 4.4 (sagit)."""
import argparse
import json
import shutil
from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected 1 occurrence of patch target, found {count}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def integrate(kernel: Path, exfat_src: Path) -> None:
    if not (exfat_src / "super.c").is_file() or not (exfat_src / "Kconfig").is_file():
        raise RuntimeError(f"Invalid exFAT source directory (missing super.c or Kconfig): {exfat_src}")

    dst = kernel / "fs/exfat"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        exfat_src,
        dst,
        ignore=shutil.ignore_patterns(".git", ".github", "README.md"),
    )

    # Remove Kconfig select symbols that do not exist in Linux 4.4 (BUFFER_HEAD, LEGACY_DIRECT_IO)
    exfat_kcfg = dst / "Kconfig"
    kcfg_text = exfat_kcfg.read_text(encoding="utf-8")
    stripped_selects: list[str] = []
    for sym in ("BUFFER_HEAD", "LEGACY_DIRECT_IO"):
        line = f"\tselect {sym}\n"
        if line in kcfg_text:
            kcfg_text = kcfg_text.replace(line, "")
            stripped_selects.append(sym)
    # Ensure NLS_UTF8 is selected so default iocharset="utf8" always works out of the box
    if "\tselect NLS_UTF8\n" not in kcfg_text and "\tselect NLS\n" in kcfg_text:
        kcfg_text = kcfg_text.replace("\tselect NLS\n", "\tselect NLS\n\tselect NLS_UTF8\n", 1)
    exfat_kcfg.write_text(kcfg_text, encoding="utf-8", newline="\n")

    # Wire fs/exfat/Kconfig into fs/Kconfig right after fs/fat/Kconfig
    fs_kcfg = kernel / "fs/Kconfig"
    if 'source "fs/exfat/Kconfig"' not in fs_kcfg.read_text(encoding="utf-8"):
        replace_once(
            fs_kcfg,
            'source "fs/fat/Kconfig"\n',
            'source "fs/fat/Kconfig"\nsource "fs/exfat/Kconfig"\n',
        )

    # Wire fs/exfat/ into fs/Makefile right after fs/fat/
    fs_mk = kernel / "fs/Makefile"
    if "CONFIG_EXFAT_FS" not in fs_mk.read_text(encoding="utf-8"):
        replace_once(
            fs_mk,
            "obj-$(CONFIG_FAT_FS)\t\t+= fat/\n",
            "obj-$(CONFIG_FAT_FS)\t\t+= fat/\nobj-$(CONFIG_EXFAT_FS)\t\t+= exfat/\n",
        )

    report = {
        "exfat_builtin": "CONFIG_EXFAT_FS=y",
        "exfat_default_iocharset": "utf8 (CONFIG_NLS_UTF8=y)",
        "stripped_non_4_4_selects": stripped_selects,
    }
    (kernel / "builtin-exfat-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument(
        "exfat",
        type=Path,
        help="Path to namjaejeon/linux-exfat-oot (for-kernel-version-from-4.1.0) checkout",
    )
    args = parser.parse_args()
    integrate(args.kernel.resolve(), args.exfat.resolve())
