#!/bin/bash
# 按 slug 生成 .config。
# 用法：gen-config.sh <slug> <zwrt_dir> <output_config> <common_config>
set -euo pipefail

SLUG="${1:?slug required}"
ZWRT_DIR="${2:?zwrt dir required}"
OUTPUT="${3:-.config}"
COMMON_CONFIG="${4:-configs/common.config}"

# 基础配置
if [ -f "$COMMON_CONFIG" ]; then
    cat "$COMMON_CONFIG" > "$OUTPUT"
else
    : > "$OUTPUT"
fi
echo "" >> "$OUTPUT"
echo "# ==== Device: $SLUG ====" >> "$OUTPUT"

# 自动探测 device 所属 target
detect_and_write_target() {
    local slug="$1"
    local zwrt="$2"
    local out="$3"

    local mk_file=""
    # 优先精确匹配 define Device/<slug>
    mk_file=$(grep -rlE "^[[:space:]]*define Device/${slug}[[:space:]]*$" \
                "$zwrt/target/linux/" --include="*.mk" 2>/dev/null | head -1)

    # 备选：出现在 DEVICE_<slug> 定义中
    if [ -z "$mk_file" ]; then
        mk_file=$(grep -rlE "DEVICE_${slug}\b" \
                    "$zwrt/target/linux/" --include="*.mk" 2>/dev/null | head -1)
    fi

    if [ -z "$mk_file" ]; then
        return 1
    fi

    local rel vendor subtarget
    rel="${mk_file#"$zwrt/target/linux/"}"
    vendor=$(echo "$rel" | cut -d'/' -f1)
    subtarget=$(basename "$mk_file" .mk)

    # 如果 mk 文件是 Makefile，用它所在目录名做 subtarget
    if [ "$subtarget" = "Makefile" ]; then
        subtarget=$(basename "$(dirname "$mk_file")")
    fi

    local target="${vendor}_${subtarget}"

    {
        echo "CONFIG_TARGET_${vendor}=y"
        echo "CONFIG_TARGET_${target}=y"
        echo "CONFIG_TARGET_${target}_DEVICE_${slug}=y"
    } >> "$out"

    echo "# Detected target: ${target} (from ${mk_file#"$zwrt/"})" >> "$out"
    return 0
}

if ! detect_and_write_target "$SLUG" "$ZWRT_DIR" "$OUTPUT"; then
    echo "WARN: 无法在 ZWRT 中自动定位设备 $SLUG 的 target，回退到 zte_zx279133" >&2
    {
        echo "CONFIG_TARGET_zte=y"
        echo "CONFIG_TARGET_zte_zx279133=y"
        echo "CONFIG_TARGET_zte_zx279133_DEVICE_${SLUG}=y"
    } >> "$OUTPUT"
fi

echo "=== gen-config.sh: $SLUG ==="
grep "^CONFIG_TARGET" "$OUTPUT"