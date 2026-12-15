#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Integrate pinned WireGuard/wireguard-linux-compat (v1.0.20220627) into Linux 4.4 kernel tree (idempotent)."""
import argparse
import json
import re
import shutil
from pathlib import Path


def integrate(kernel: Path, wg_repo: Path) -> None:
    wg_src = wg_repo / "src" if (wg_repo / "src/Kconfig").is_file() else wg_repo
    if not (wg_src / "Kconfig").is_file() or not (wg_src / "main.c").is_file():
        raise RuntimeError(f"Invalid wireguard-linux-compat source dir: {wg_src}")

    dst = kernel / "net/wireguard"
    if dst.is_symlink() or dst.exists():
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        else:
            shutil.rmtree(dst)
    shutil.copytree(wg_src, dst, ignore=shutil.ignore_patterns(".git", "tests"))

    # Wire net/wireguard into net/Makefile right after CONFIG_NETFILTER
    net_mk = kernel / "net/Makefile"
    mk_text = net_mk.read_text(encoding="utf-8")
    if "CONFIG_WIREGUARD" not in mk_text:
        new_mk, n = re.subn(
            r"^(obj-\$\(CONFIG_NETFILTER\).*\+=.*)$",
            r"\1\nobj-$(CONFIG_WIREGUARD)\t\t+= wireguard/",
            mk_text,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError(f"{net_mk}: failed to locate CONFIG_NETFILTER anchor")
        net_mk.write_text(new_mk, encoding="utf-8", newline="\n")

    # Wire net/wireguard/Kconfig into net/Kconfig right after `if INET`
    net_kcfg = kernel / "net/Kconfig"
    kcfg_text = net_kcfg.read_text(encoding="utf-8")
    if 'source "net/wireguard/Kconfig"' not in kcfg_text:
        new_kcfg, n = re.subn(
            r"^if INET$",
            'if INET\nsource "net/wireguard/Kconfig"',
            kcfg_text,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError(f"{net_kcfg}: failed to locate `if INET` anchor")
        net_kcfg.write_text(new_kcfg, encoding="utf-8", newline="\n")

    report = {
        "wireguard_builtin": "CONFIG_WIREGUARD=y",
        "dest": "net/wireguard",
    }
    (kernel / "builtin-wireguard-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument("wireguard", type=Path, help="Path to wireguard-linux-compat checkout")
    args = parser.parse_args()
    integrate(args.kernel.resolve(), args.wireguard.resolve())
