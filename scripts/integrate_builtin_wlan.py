#!/usr/bin/env python3
"""Integrate pinned LineageOS 15.1 (4.4.78 msm8998) qcacld-3.0 WLAN driver as built-in (=y) for Xiaomi Mi 6 (sagit)."""
import argparse
import json
import re
import shutil
from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected 1 occurrence of patch target, found {count}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def strip_werror(root: Path) -> list[str]:
    modified: list[str] = []
    for p in list(root.rglob("Makefile")) + list(root.rglob("Kbuild")):
        text = p.read_text(encoding="utf-8", errors="ignore")
        new_text = re.sub(r"(^|[\s=])-Werror(\b|\\)", r"\1-Wno-error\2", text, flags=re.M)
        if new_text != text:
            p.write_text(new_text, encoding="utf-8", newline="\n")
            modified.append(str(p.relative_to(root)))
    return modified


def integrate(kernel: Path, wlan_tree: Path) -> None:
    # Support passing either the repo root (with drivers/staging/...) or a direct staging dir
    src_base = wlan_tree / "drivers/staging" if (wlan_tree / "drivers/staging/qcacld-3.0").is_dir() else wlan_tree
    staging = kernel / "drivers/staging"

    # 1. Copy qcacld-3.0, qca-wifi-host-cmn, fw-api into drivers/staging/
    for name in ("qcacld-3.0", "qca-wifi-host-cmn", "fw-api"):
        src = src_base / name
        dst = staging / name
        if not src.is_dir():
            raise RuntimeError(f"Missing {src}")
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    # 2. Fix WLAN_ROOT for out-of-tree (O=out) builds and strip -Werror for modern GCC
    qcacld_kbuild = staging / "qcacld-3.0/Kbuild"
    kbuild_text = qcacld_kbuild.read_text(encoding="utf-8")
    if "WLAN_ROOT := $(srctree)/drivers/staging/qcacld-3.0" not in kbuild_text:
        replace_once(
            qcacld_kbuild,
            "WLAN_ROOT := drivers/staging/qcacld-3.0",
            "WLAN_ROOT := $(srctree)/drivers/staging/qcacld-3.0",
        )
    wlan_werror_fixed = strip_werror(staging / "qcacld-3.0")

    # 3. Wire qcacld-3.0 into drivers/staging/{Makefile,Kconfig}
    staging_mk = staging / "Makefile"
    mk_text = staging_mk.read_text(encoding="utf-8")
    if "qcacld-3.0" not in mk_text:
        if not mk_text.endswith("\n"):
            mk_text += "\n"
        staging_mk.write_text(
            mk_text + "obj-$(CONFIG_QCA_CLD_WLAN)\t+= qcacld-3.0/\n",
            encoding="utf-8",
            newline="\n",
        )

    staging_kcfg = staging / "Kconfig"
    if "qcacld-3.0/Kconfig" not in staging_kcfg.read_text(encoding="utf-8"):
        replace_once(
            staging_kcfg,
            "endif # STAGING",
            'source "drivers/staging/qcacld-3.0/Kconfig"\n\nendif # STAGING',
        )

    # Note: Unlike sdm845 (dipper), msm8998 (sagit) already has CONFIG_SND_SOC_MSM8998=y audio
    # built-in in sagit-o-oss, and qcacld-3.0 registers via late_initcall(hdd_module_init) + icnss
    # automatically without needing a /sys/kernel/boot_wlan/boot_wlan trigger.
    report = {
        "wlan_builtin": "CONFIG_QCA_CLD_WLAN=y",
        "wlan_driver_init": "late_initcall(hdd_module_init) via icnss",
        "audio_builtin": "native in sagit-o-oss (CONFIG_SND_SOC_MSM8998=y)",
        "wlan_werror_stripped": wlan_werror_fixed,
    }
    (kernel / "builtin-wlan-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument(
        "wlan",
        type=Path,
        help="Path to LineageOS msm8998 kernel checkout containing drivers/staging/{qcacld-3.0,qca-wifi-host-cmn,fw-api}",
    )
    args = parser.parse_args()
    integrate(args.kernel.resolve(), args.wlan.resolve())
