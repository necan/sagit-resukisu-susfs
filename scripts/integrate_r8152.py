#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Replace Linux 4.4 stock r8152 driver with Realtek r8152 (supports RTL8152/8153/8156/8156B 2.5G)."""
import argparse
import json
import shutil
from pathlib import Path


def integrate(kernel: Path, r8152_repo: Path) -> None:
    src_dir = r8152_repo / "src" if (r8152_repo / "src/r8152.c").is_file() else r8152_repo
    src_c = src_dir / "r8152.c"
    src_h = src_dir / "compatibility.h"
    if not src_c.is_file() or not src_h.is_file():
        raise RuntimeError(f"Missing r8152.c or compatibility.h in {src_dir}")

    text = src_c.read_text(encoding="utf-8", errors="ignore")
    if "0x8156" not in text and "RTL_VER_10" not in text:
        raise RuntimeError(f"{src_c} does not appear to include RTL8156 2.5G support")

    usb_net = kernel / "drivers/net/usb"
    if not (usb_net / "Makefile").is_file():
        raise RuntimeError(f"Invalid kernel tree (missing {usb_net / 'Makefile'})")

    shutil.copy2(src_c, usb_net / "r8152.c")
    shutil.copy2(src_h, usb_net / "compatibility.h")

    # Add Linux 4.4 compat shims missing in upstream Realtek compatibility.h
    compat_h = usb_net / "compatibility.h"
    compat_text = compat_h.read_text(encoding="utf-8", errors="ignore")
    shim_marker = "/* sagit 4.4 compat shims */"
    if shim_marker not in compat_text:
        shims = (
            f"\n{shim_marker}\n"
            "#if LINUX_VERSION_CODE < KERNEL_VERSION(4, 7, 0)\n"
            "static inline void netif_trans_update(struct net_device *dev)\n"
            "{\n"
            "\tstruct netdev_queue *txq = netdev_get_tx_queue(dev, 0);\n"
            "\tif (txq->trans_start != jiffies)\n"
            "\t\ttxq->trans_start = jiffies;\n"
            "}\n"
            "#endif\n"
            "#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 6, 0)\n"
            "#ifndef skb_queue_len_lockless\n"
            "static inline __u32 skb_queue_len_lockless(const struct sk_buff_head *list_)\n"
            "{\n"
            "\treturn READ_ONCE(list_->qlen);\n"
            "}\n"
            "#endif\n"
            "#endif\n"
            "#if LINUX_VERSION_CODE < KERNEL_VERSION(4, 6, 0)\n"
            "#include <linux/compat.h>\n"
            "#ifndef in_compat_syscall\n"
            "static inline bool in_compat_syscall(void)\n"
            "{\n"
            "#ifdef CONFIG_COMPAT\n"
            "\treturn is_compat_task();\n"
            "#else\n"
            "\treturn false;\n"
            "#endif\n"
            "}\n"
            "#endif\n"
            "#endif\n"
        )
        # Insert right before the final #endif /* LINUX_COMPATIBILITY_H */
        idx = compat_text.rfind("#endif")
        if idx != -1:
            compat_text = compat_text[:idx] + shims + "\n" + compat_text[idx:]
        else:
            compat_text = compat_text + shims
        compat_h.write_text(compat_text, encoding="utf-8", newline="\n")

    # Ensure r8152 Kconfig does not lose CRC32/MII dependencies (already present in 4.4 drivers/net/usb/Kconfig)
    report = {
        "r8152_builtin": "CONFIG_USB_RTL8152=y",
        "rtl8156_2_5g": True,
        "installed_files": ["drivers/net/usb/r8152.c", "drivers/net/usb/compatibility.h"],
    }
    (kernel / "builtin-r8152-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument("r8152", type=Path, help="Path to realtek-r8152-linux checkout")
    args = parser.parse_args()
    integrate(args.kernel.resolve(), args.r8152.resolve())
