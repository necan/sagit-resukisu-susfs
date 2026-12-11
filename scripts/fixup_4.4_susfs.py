#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Linux 4.4.78 (Xiaomi Mi 6 / sagit-o-oss) 专用 SUSFS v2.4.0 + BakaSU(ReSukiSU) 适配修复。

分两阶段运行（幂等，可重复执行）：
  --stage pre-hooks:
    1) include/linux/susfs_def.h: 删除 4.4 不存在的 #include <linux/bits.h>（同文件下一行已含 bitops.h）
    2) fs/proc/task_mmu.c: 在无 smaps_rollup 的 4.4.78 show_smap() 移植 Hunk #4（SUS_MAP 隐藏），清理 .rej
    3) kernel/sys.c: 在 4.4.78 SYSCALL_DEFINE1(newuname) 移植 Hunk #4（SUSFS_SPOOF_UNAME），清理 .rej
    4) KernelSU/kernel/Kconfig: 去掉 config KSU_SUSFS 对 THREAD_INFO_IN_TASK 的依赖
       （4.4 无 CONFIG_THREAD_INFO_IN_TASK，但 arm64 thread_info.flags 本身是 64 位 unsigned long，
         且 susfs_patch_to_4.4.patch 已用 test_thread_flag() 完整适配）

  --stage post-hooks:
    5) fs/stat.c: 补 vfs_fstatat() 的 struct filename *fname 声明、&flags -> &flag、extern filename_lookup 声明
    6) fs/open.c: 确保 extern filename_lookup 声明存在
"""
import argparse
import pathlib
import sys


def write_lf(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def stage_pre_hooks(tree: pathlib.Path) -> None:
    changed: list[str] = []

    # 1) include/linux/susfs_def.h: 4.4 has no <linux/bits.h>
    susfs_def = tree / "include/linux/susfs_def.h"
    if not susfs_def.is_file():
        raise SystemExit(f"[!] 缺少 {susfs_def}")
    s = susfs_def.read_text(encoding="utf-8")
    if "#include <linux/bits.h>\n" in s:
        write_lf(susfs_def, s.replace("#include <linux/bits.h>\n", "", 1))
        changed.append("include/linux/susfs_def.h: 移除 4.4 不存在的 #include <linux/bits.h>")
    else:
        print("  [=] include/linux/susfs_def.h: 已无 <linux/bits.h>")

    # 2) fs/proc/task_mmu.c:
    #    2a) 4.4.78 没有 show_vma_header_prefix()，在 show_map_vma() 之前补一个等价 static helper
    #    2b) 无 smaps_rollup 的 4.4.78 show_smap() 移植 Hunk #4（SUS_MAP 隐藏）
    task_mmu = tree / "fs/proc/task_mmu.c"
    s = task_mmu.read_text(encoding="utf-8")
    vma_hdr_helper = (
        "#ifdef CONFIG_KSU_SUSFS_OPEN_REDIRECT\n"
        "static void\n"
        "show_vma_header_prefix(struct seq_file *m, unsigned long start,\n"
        "\t\t       unsigned long end, vm_flags_t flags,\n"
        "\t\t       unsigned long long pgoff, dev_t dev,\n"
        "\t\t       unsigned long ino)\n"
        "{\n"
        "\tseq_setwidth(m, 25 + sizeof(void *) * 6 - 1);\n"
        "\tseq_printf(m, \"%08lx-%08lx %c%c%c%c %08llx %02x:%02x %lu \",\n"
        "\t\t   start,\n"
        "\t\t   end,\n"
        "\t\t   flags & VM_READ ? 'r' : '-',\n"
        "\t\t   flags & VM_WRITE ? 'w' : '-',\n"
        "\t\t   flags & VM_EXEC ? 'x' : '-',\n"
        "\t\t   flags & VM_MAYSHARE ? 's' : 'p',\n"
        "\t\t   pgoff,\n"
        "\t\t   MAJOR(dev), MINOR(dev), ino);\n"
        "}\n"
        "#endif\n\n"
    )
    show_map_anchor = "static void\nshow_map_vma(struct seq_file *m, struct vm_area_struct *vma, int is_pid)\n"
    if "show_vma_header_prefix(struct seq_file *m" in s:
        print("  [=] fs/proc/task_mmu.c: show_vma_header_prefix() 已存在")
    elif s.count(show_map_anchor) == 1:
        s = s.replace(show_map_anchor, vma_hdr_helper + show_map_anchor, 1)
        changed.append("fs/proc/task_mmu.c: 补 4.4.78 缺失的 show_vma_header_prefix() helper")
    else:
        raise SystemExit(
            f"[!] fs/proc/task_mmu.c: 未找到 show_map_vma() 锚点（命中 {s.count(show_map_anchor)} 次）"
        )

    old_smap = (
        "\tmemset(&mss, 0, sizeof mss);\n"
        "\t/* mmap_sem is held in m_start */\n"
        "\twalk_page_vma(vma, &smaps_walk);\n"
    )
    new_smap = (
        "#ifdef CONFIG_KSU_SUSFS_SUS_MAP\n"
        "\tif (vma->vm_file && SUSFS_IS_INODE_SUS_MAP(file_inode(vma->vm_file))) {\n"
        "\t\tm_cache_vma(m, vma);\n"
        "\t\treturn 0;\n"
        "\t}\n"
        "#endif\n"
        "\tmemset(&mss, 0, sizeof mss);\n"
        "\t/* mmap_sem is held in m_start */\n"
        "\twalk_page_vma(vma, &smaps_walk);\n"
    )
    if "if (vma->vm_file && SUSFS_IS_INODE_SUS_MAP(file_inode(vma->vm_file)))" in s:
        print("  [=] fs/proc/task_mmu.c: show_smap SUS_MAP 已存在")
    elif s.count(old_smap) == 1:
        s = s.replace(old_smap, new_smap, 1)
        changed.append("fs/proc/task_mmu.c: 移植 show_smap() SUS_MAP 隐藏 (= Hunk #4)")
    else:
        raise SystemExit(
            f"[!] fs/proc/task_mmu.c: 未找到 4.4.78 show_smap() 锚点（命中 {s.count(old_smap)} 次）"
        )
    if s != task_mmu.read_text(encoding="utf-8"):
        write_lf(task_mmu, s)

    # 3) fs/proc/base.c: 4.4.78 无 <linux/cpufreq_times.h>，patch fuzz 会把
    #    #include <linux/susfs_def.h> 贴进 #ifdef CONFIG_HARDWALL 里面（arm64 未开启），
    #    导致 SUSFS_IS_INODE_OPEN_REDIRECT / SUSFS_IS_INODE_SUS_MAP 未定义 -> 移出到 #ifdef 外。
    base_c = tree / "fs/proc/base.c"
    sb = base_c.read_text(encoding="utf-8")
    inc_block = (
        "#if defined(CONFIG_KSU_SUSFS_SUS_MAP) || defined(CONFIG_KSU_SUSFS_OPEN_REDIRECT)\n"
        "#include <linux/susfs_def.h>\n"
        "#endif // #if defined(CONFIG_KSU_SUSFS_SUS_MAP) || defined(CONFIG_KSU_SUSFS_OPEN_REDIRECT)\n"
    )
    posix_inc = "#include <linux/posix-timers.h>\n"
    hardwall = "#ifdef CONFIG_HARDWALL\n"
    if inc_block + hardwall in sb:
        print("  [=] fs/proc/base.c: susfs_def.h 已位于 CONFIG_HARDWALL 之外")
    else:
        sb_clean = sb.replace(inc_block, "")
        if sb_clean.count(posix_inc + hardwall) != 1:
            raise SystemExit("[!] fs/proc/base.c: 未找到 posix-timers.h + CONFIG_HARDWALL 锚点")
        sb_fixed = sb_clean.replace(posix_inc + hardwall, posix_inc + inc_block + hardwall, 1)
        write_lf(base_c, sb_fixed)
        changed.append("fs/proc/base.c: 将 #include <linux/susfs_def.h> 移出 #ifdef CONFIG_HARDWALL")

    # 3b) fs/proc/cmdline.c: 4.4.78 未间接包含 <linux/jump_label.h>，static_branch_likely() 需要它
    cmdline_c = tree / "fs/proc/cmdline.c"
    scmd = cmdline_c.read_text(encoding="utf-8")
    if "#include <linux/jump_label.h>" in scmd:
        print("  [=] fs/proc/cmdline.c: 已包含 <linux/jump_label.h>")
    elif "#include <linux/seq_file.h>\n" in scmd:
        write_lf(
            cmdline_c,
            scmd.replace(
                "#include <linux/seq_file.h>\n",
                "#include <linux/seq_file.h>\n#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG\n#include <linux/jump_label.h>\n#endif\n",
                1,
            ),
        )
        changed.append("fs/proc/cmdline.c: 补 #include <linux/jump_label.h>")
    else:
        raise SystemExit("[!] fs/proc/cmdline.c: 未找到 #include <linux/seq_file.h>")

    # 4) kernel/sys.c: Hunk #4 (SYSCALL_DEFINE1(newuname) in 4.4.78)
    sys_c = tree / "kernel/sys.c"
    s = sys_c.read_text(encoding="utf-8")
    old_uname = (
        "SYSCALL_DEFINE1(newuname, struct new_utsname __user *, name)\n"
        "{\n"
        "\tint errno = 0;\n"
        "\n"
        "\tdown_read(&uts_sem);\n"
        "\tif (copy_to_user(name, utsname(), sizeof *name))\n"
        "\t\terrno = -EFAULT;\n"
        "\tup_read(&uts_sem);\n"
    )
    new_uname = (
        "#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME\n"
        "extern struct static_key_false susfs_is_uname_spoof_buffer_set;\n"
        "extern void susfs_spoof_uname(struct new_utsname* tmp);\n"
        "#endif\n"
        "SYSCALL_DEFINE1(newuname, struct new_utsname __user *, name)\n"
        "{\n"
        "\tstruct new_utsname tmp;\n"
        "\tint errno = 0;\n"
        "\n"
        "\tdown_read(&uts_sem);\n"
        "\tmemcpy(&tmp, utsname(), sizeof(tmp));\n"
        "#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME\n"
        "\tif (static_branch_likely(&susfs_is_uname_spoof_buffer_set))\n"
        "\t\tsusfs_spoof_uname(&tmp);\n"
        "#endif\n"
        "\tup_read(&uts_sem);\n"
        "\tif (copy_to_user(name, &tmp, sizeof(tmp)))\n"
        "\t\terrno = -EFAULT;\n"
    )
    if "susfs_spoof_uname(&tmp);" in s:
        print("  [=] kernel/sys.c: newuname SUSFS_SPOOF_UNAME 已存在")
    elif s.count(old_uname) == 1:
        write_lf(sys_c, s.replace(old_uname, new_uname, 1))
        changed.append("kernel/sys.c: 移植 newuname() SUSFS_SPOOF_UNAME (= Hunk #4)")
    else:
        raise SystemExit(
            f"[!] kernel/sys.c: 未找到 4.4.78 newuname() 锚点（命中 {s.count(old_uname)} 次）"
        )

    # 清理已处理的 .rej（仅限已知两处，避免掩盖未知拒绝）
    expected_rejs = {
        tree / "fs/proc/task_mmu.c.rej",
        tree / "kernel/sys.c.rej",
    }
    for rej in sorted(tree.rglob("*.rej")):
        if "KernelSU" in rej.parts:
            continue
        if rej in expected_rejs:
            rej.unlink()
            changed.append(f"删除已修复的 {rej.relative_to(tree)}")
        else:
            raise SystemExit(f"[!] 发现未预期的 .rej 文件: {rej.relative_to(tree)}")

    # 4) KernelSU/kernel/Kconfig: 允许在无 CONFIG_THREAD_INFO_IN_TASK 的 4.4 arm64 上启用 KSU_SUSFS
    ksu_kconfig = tree / "KernelSU/kernel/Kconfig"
    if ksu_kconfig.is_file():
        ks = ksu_kconfig.read_text(encoding="utf-8")
        old_dep = "config KSU_SUSFS\n\tbool \"SUSFS Inline Hook\"\n\tdepends on THREAD_INFO_IN_TASK && 64BIT\n"
        new_dep = "config KSU_SUSFS\n\tbool \"SUSFS Inline Hook\"\n\tdepends on 64BIT\n"
        if old_dep in ks:
            write_lf(ksu_kconfig, ks.replace(old_dep, new_dep, 1))
            changed.append("KernelSU/kernel/Kconfig: KSU_SUSFS 去除 4.4 不存在的 THREAD_INFO_IN_TASK 依赖")
        elif "config KSU_SUSFS\n\tbool \"SUSFS Inline Hook\"\n\tdepends on 64BIT\n" in ks:
            print("  [=] KernelSU/kernel/Kconfig: KSU_SUSFS 依赖已适配 4.4")
        else:
            raise SystemExit("[!] KernelSU/kernel/Kconfig: 未找到预期的 config KSU_SUSFS 依赖行")

    # 6) KernelSU/kernel/feature/selinux_hide/selinux_hide_auto.c:
    #    老 4.4（如 4.4.78）没有 kmemdup_nul()，新版 4.4.153 已回移到 include/linux/string.h，按需补齐
    se_hide = tree / "KernelSU/kernel/feature/selinux_hide/selinux_hide_auto.c"
    string_h = tree / "include/linux/string.h"
    has_kmemdup_nul = string_h.is_file() and ("kmemdup_nul(" in string_h.read_text(encoding="utf-8", errors="ignore"))
    if se_hide.is_file() and not has_kmemdup_nul:
        shs = se_hide.read_text(encoding="utf-8")
        anchor_se = "static bool ksu_selinux_hide_keep_backup __read_mostly = false;\n"
        kmemdup_compat = (
            "#if LINUX_VERSION_CODE < KERNEL_VERSION(4, 7, 0)\n"
            "static inline char *kmemdup_nul(const char *s, size_t len, gfp_t gfp)\n"
            "{\n"
            "\tchar *buf;\n"
            "\tif (!s)\n"
            "\t\treturn NULL;\n"
            "\tbuf = kmalloc(len + 1, gfp);\n"
            "\tif (buf) {\n"
            "\t\tmemcpy(buf, s, len);\n"
            "\t\tbuf[len] = '\\0';\n"
            "\t}\n"
            "\treturn buf;\n"
            "}\n"
            "#endif\n\n"
        )
        if "static inline char *kmemdup_nul(" in shs:
            print("  [=] selinux_hide_auto.c: kmemdup_nul() 兼容已存在")
        elif shs.count(anchor_se) == 1:
            write_lf(se_hide, shs.replace(anchor_se, kmemdup_compat + anchor_se, 1))
            changed.append("KernelSU/kernel/feature/selinux_hide/selinux_hide_auto.c: 补 4.4 缺失的 kmemdup_nul()")
        else:
            raise SystemExit("[!] selinux_hide_auto.c: 未找到 ksu_selinux_hide_keep_backup 锚点")

    # 6b) fs/namespace.c: 修复小米 sagit-o-oss 遗留的 mnt->mnt.data 双重释放（Double-Free）Bug：
    #     free_vfsmnt() 已调用 kfree(mnt->mnt.data)，但 vfs_kern_mount()/clone_mnt() 的错误路径
    #     在调用 free_vfsmnt(mnt) 前又重复 kfree(mnt->mnt.data)，导致 Android 8.0 首次挂载
    #     sdcardfs (derive_gid 失败回退) 时直接破坏 kmalloc freelist 引发 Kernel Panic。
    ns_c = tree / "fs/namespace.c"
    if ns_c.is_file():
        sns = ns_c.read_text(encoding="utf-8")
        dup_free_1 = "\tif (IS_ERR(root)) {\n\t\tkfree(mnt->mnt.data);\n\t\tmnt_free_id(mnt);\n\t\tfree_vfsmnt(mnt);\n"
        fix_free_1 = "\tif (IS_ERR(root)) {\n\t\tmnt_free_id(mnt);\n\t\tfree_vfsmnt(mnt);\n"
        dup_free_2 = " out_free:\n\tkfree(mnt->mnt.data);\n\tmnt_free_id(mnt);\n\tfree_vfsmnt(mnt);\n"
        fix_free_2 = " out_free:\n\tmnt_free_id(mnt);\n\tfree_vfsmnt(mnt);\n"
        ns_changed = False
        if dup_free_1 in sns:
            sns = sns.replace(dup_free_1, fix_free_1, 1)
            ns_changed = True
        if dup_free_2 in sns:
            sns = sns.replace(dup_free_2, fix_free_2, 1)
            ns_changed = True
        if ns_changed:
            write_lf(ns_c, sns)
            changed.append("fs/namespace.c: 移除 vfs_kern_mount()/clone_mnt() 重复的 kfree(mnt->mnt.data)")
        else:
            print("  [=] fs/namespace.c: 已无重复 kfree(mnt->mnt.data)")

    print("pre-hooks fixup 完成:")
    for c in changed:
        print("  - " + c)
    if not changed:
        print("  （无改动）")


def stage_post_hooks(tree: pathlib.Path) -> None:
    changed: list[str] = []

    # 5) fs/stat.c: vfs_fstatat() 在 4.4 中使用单数 flag，且缺少 fname 与 filename_lookup 声明
    stat_c = tree / "fs/stat.c"
    s = stat_c.read_text(encoding="utf-8")

    anchor = (
        "int vfs_fstatat(int dfd, const char __user *filename, struct kstat *stat,\n"
        "\t\tint flag)\n"
        "{\n"
        "\tstruct path path;\n"
        "\tint error = -EINVAL;\n"
        "\tunsigned int lookup_flags = 0;\n"
    )
    seg_before_retry = s.split("int vfs_fstatat", 1)[-1].split("retry:", 1)[0]
    if "\tstruct filename *fname = NULL;" in seg_before_retry:
        print("  [=] fs/stat.c: fname 已声明")
    elif anchor in s:
        s = s.replace(
            anchor,
            anchor + "#ifdef CONFIG_KSU_SUSFS\n\tstruct filename *fname = NULL;\n#endif\n",
            1,
        )
        changed.append("fs/stat.c: 在 vfs_fstatat() 补 struct filename *fname 声明")
    else:
        raise SystemExit("[!] fs/stat.c: 未找到 4.4 vfs_fstatat() 函数头")

    if "ksu_handle_stat(&dfd, &fname, &flags);" in s:
        s = s.replace(
            "ksu_handle_stat(&dfd, &fname, &flags);",
            "ksu_handle_stat(&dfd, &fname, &flag);",
            1,
        )
        changed.append("fs/stat.c: ksu_handle_stat(&dfd, &fname, &flags) -> &flag")

    marker = "extern struct static_key_true ksu_su_compat_enabled;"
    decl = (
        "extern int filename_lookup(int dfd, struct filename *name, unsigned flags,\n"
        "\t\t\t\tstruct path *path, struct path *root);"
    )
    if "extern int filename_lookup" in s:
        print("  [=] fs/stat.c: filename_lookup 已声明")
    elif marker in s:
        s = s.replace(marker, marker + "\n" + decl, 1)
        changed.append("fs/stat.c: 补 extern filename_lookup 声明")
    else:
        raise SystemExit("[!] fs/stat.c: 未找到注入的 extern 块标记")
    write_lf(stat_c, s)

    # 6) fs/open.c: 确保 extern filename_lookup 存在
    open_c = tree / "fs/open.c"
    so = open_c.read_text(encoding="utf-8")
    if "filename_lookup(" in so:
        if "extern int filename_lookup" in so:
            print("  [=] fs/open.c: filename_lookup 已声明")
        elif marker in so:
            write_lf(open_c, so.replace(marker, marker + "\n" + decl, 1))
            changed.append("fs/open.c: 补 extern filename_lookup 声明")
        else:
            raise SystemExit("[!] fs/open.c: 未找到注入的 extern 块标记")

    # 校验
    s_chk = stat_c.read_text(encoding="utf-8")
    seg_chk = s_chk.split("int vfs_fstatat", 1)[-1].split("retry:", 1)[0]
    ok = (
        "struct filename *fname = NULL;" in seg_chk
        and "ksu_handle_stat(&dfd, &fname, &flag);" in s_chk
        and "extern int filename_lookup" in s_chk
        and "extern int filename_lookup" in open_c.read_text(encoding="utf-8")
    )
    if not ok:
        raise SystemExit("[!] post-hooks 校验未通过")

    print("post-hooks fixup 完成:")
    for c in changed:
        print("  - " + c)
    if not changed:
        print("  （无改动）")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("tree", type=pathlib.Path, help="Kernel source tree")
    parser.add_argument(
        "--stage",
        choices=("pre-hooks", "post-hooks", "all"),
        default="all",
    )
    args = parser.parse_args()
    tree = args.tree.resolve()
    if not (tree / "fs/stat.c").is_file():
        sys.exit(f"[!] 无效内核树: {tree}")

    if args.stage in ("pre-hooks", "all"):
        stage_pre_hooks(tree)
    if args.stage in ("post-hooks", "all"):
        stage_post_hooks(tree)


if __name__ == "__main__":
    main()
