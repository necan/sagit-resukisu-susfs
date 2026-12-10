#!/bin/bash
# 为 Linux 4.4.78 (小米 6 / sagit-o-oss) 集成 SUSFS v2.4.0 + BakaSU(ReSukiSU) inline hooks
# 用法: integrate_susfs.sh <内核树>
#
# 顺序很重要：
#   1) 打 SUSFS v2.4.0 (4.4) 内核侧补丁
#   2) 接线 KernelSU（必须先建好 drivers/kernelsu 符号链接，注入器依赖它检测 BakaSU 钩子）
#   3) 4.4.78 pre-hooks fixup（移除 <linux/bits.h>、移植 task_mmu.c/sys.c 两处 .rej、
#      去掉 KSU_SUSFS 对 THREAD_INFO_IN_TASK 的依赖）
#   4) 注入 BakaSU inline hooks
#   5) 4.4.78 post-hooks fixup（修正 fs/stat.c 的 fname/&flag/filename_lookup 与 fs/open.c 声明）
#   6) 校验 BakaSU inline_hook_check.mk 所需的全部 8 个钩子与不兼容旧钩子
set -euo pipefail

TREE=$(realpath "${1:?用法: integrate_susfs.sh <内核树>}")
HERE=$(cd "$(dirname "$0")" && pwd)
PATCHES="$HERE/../patches"
cd "$TREE"

echo "=== [1/6] 应用 SUSFS v2.4.0 4.4 内核补丁 ==="
if [ -f fs/susfs.c ] && grep -q "SUSFS_VERSION" include/linux/susfs.h 2>/dev/null; then
  echo "[=] SUSFS 已存在，跳过"
else
  set +e
  patch -p1 -l --forward --fuzz=3 --no-backup-if-mismatch < "$PATCHES/susfs_patch_to_4.4.patch"
  rc=$?
  set -e
  echo "[i] patch 退出码=$rc"
fi

echo "=== [2/6] 接线 KernelSU（必须先于注入器）==="
bash "$HERE/wire_kernelsu.sh" "$TREE"

echo "=== [3/6] 4.4.78 pre-hooks fixup + 清理 .rej ==="
python3 "$HERE/fixup_4.4_susfs.py" "$TREE" --stage pre-hooks
REJ=$(find . -name '*.rej' -not -path './KernelSU/*' | wc -l)
[ "$REJ" -eq 0 ] || { echo "[!] 仍有未处理的 .rej:"; find . -name '*.rej' -not -path './KernelSU/*'; exit 1; }
for f in fs/susfs.c include/linux/susfs.h include/linux/susfs_def.h; do
  [ -f "$f" ] || { echo "[!] 缺少 $f，SUSFS 补丁未成功"; exit 1; }
done
echo "[+] SUSFS $(grep -o '"v[0-9.]*"' include/linux/susfs.h | head -1) 已就位"

echo "=== [4/6] 注入 BakaSU inline hooks ==="
bash "$PATCHES/susfs_inline_hook_bakasu.sh" "$TREE"

echo "=== [5/6] 4.4.78 post-hooks fixup ==="
python3 "$HERE/fixup_4.4_susfs.py" "$TREE" --stage post-hooks

echo "=== [6/6] 校验 inline_hook_check.mk 所需的全部 8 个钩子 ==="
bad=0
check() { if grep -q "$2" "$1"; then echo "  OK  $1 : $2"; else echo "  BAD $1 : 缺少 $2"; bad=1; fi; }
check kernel/sys.c            ksu_handle_setresuid
check fs/exec.c               ksu_handle_execveat
check fs/open.c               ksu_handle_faccessat
check fs/read_write.c         ksu_handle_sys_read
check fs/stat.c               ksu_handle_stat
check fs/stat.c               ksu_handle_vfs_fstat
check kernel/reboot.c         ksu_handle_sys_reboot
check drivers/input/input.c   ksu_handle_input_handle_event

for pair in fs/read_write.c:ksu_vfs_read_hook drivers/input/input.c:ksu_input_hook \
            fs/exec.c:ksu_execveat_hook fs/read_write.c:ksu_init_rc_hook fs/stat.c:ksu_init_rc_hook; do
  f=${pair%%:*}; sym=${pair##*:}
  if grep -qw "$sym" "$f"; then echo "  BAD $f 含不兼容旧钩子 $sym"; bad=1; fi
done

[ "$bad" -eq 0 ] || { echo "[!] 钩子校验未通过，编译必定失败"; exit 1; }
echo "[+] SUSFS v2.4.0 + BakaSU inline hook 集成完成"
