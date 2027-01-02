#!/bin/bash
# 按 slug 生成 .config
set -euo pipefail

SLUG="${1:?slug required}"
ZWRT_DIR="${2:?zwrt dir required}"
OUTPUT="${3:-.config}"
COMMON_CONFIG="${4:-configs/common.config}"

if [ -f "$COMMON_CONFIG" ]; then
    cat "$COMMON_CONFIG" > "$OUTPUT"
else
    : > "$OUTPUT"
fi
echo "" >> "$OUTPUT"
echo "# ==== Device: $SLUG ====" >> "$OUTPUT"

detect_and_write_target() {
    local slug="$1" zwrt="$2" out="$3"
    local mk_file=""
    mk_file=$(grep -rlE "^[[:space:]]*define Device/${slug}[[:space:]]*$" \
                "$zwrt/target/linux/" --include="*.mk" 2>/dev/null | head -1)
    if [ -z "$mk_file" ]; then
        mk_file=$(grep -rlE "DEVICE_${slug}\b" \
                    "$zwrt/target/linux/" --include="*.mk" 2>/dev/null | head -1)
    fi
    [ -z "$mk_file" ] && return 1

    local rel vendor subtarget
    rel="${mk_file#"$zwrt/target/linux/"}"
    vendor=$(echo "$rel" | cut -d'/' -f1)
    subtarget=$(basename "$mk_file" .mk)
    [ "$subtarget" = "Makefile" ] && subtarget=$(basename "$(dirname "$mk_file")")
    local target="${vendor}_${subtarget}"

    {
        echo "CONFIG_TARGET_${vendor}=y"
        echo "CONFIG_TARGET_${target}=y"
        echo "CONFIG_TARGET_${target}_DEVICE_${slug}=y"
    } >> "$out"
    echo "# Detected target: ${target}" >> "$out"
    return 0
}

if ! detect_and_write_target "$SLUG" "$ZWRT_DIR" "$OUTPUT"; then
    echo "WARN: 回退到 zte_zx279133" >&2
    {
        echo "CONFIG_TARGET_zte=y"
        echo "CONFIG_TARGET_zte_zx279133=y"
        echo "CONFIG_TARGET_zte_zx279133_DEVICE_${SLUG}=y"
    } >> "$OUTPUT"
fi

echo "=== gen-config.sh: $SLUG ==="
grep "^CONFIG_TARGET" "$OUTPUT"