#!/usr/bin/env bash
# =============================================================================
#  setup_camera.sh
#  Interactive tool to discover V4L2 cameras, assign friendly names, pick
#  quality profiles, and generate a ready-to-use cameras.yaml snippet.
#
#  Requirements: v4l2-ctl (v4l-utils), awk, grep, sed, tput
# =============================================================================
set -euo pipefail

# ---- colours ----------------------------------------------------------------
RED='\033[0;31m'  GREEN='\033[0;32m'  YELLOW='\033[1;33m'
CYAN='\033[0;36m' BOLD='\033[1m'      RESET='\033[0m'

# ---- helpers ----------------------------------------------------------------
info()    { echo -e "${CYAN}[INFO]${RESET}  $*"; }
ok()      { echo -e "${GREEN}[ OK ]${RESET}  $*"; }
warn()    { echo -e "${YELLOW}[WARN]${RESET}  $*"; }
error()   { echo -e "${RED}[ERR ]${RESET}  $*" >&2; }
section() { echo -e "\n${BOLD}${YELLOW}══════  $*  ══════${RESET}"; }

ask() {
    # ask <prompt> <default>  → prints answer to stdout
    local prompt="$1" default="${2:-}"
    if [[ -n "$default" ]]; then
        read -rp "$(echo -e "  ${CYAN}${prompt}${RESET} [${default}]: ")" ans
        echo "${ans:-$default}"
    else
        read -rp "$(echo -e "  ${CYAN}${prompt}${RESET}: ")" ans
        echo "$ans"
    fi
}

check_dep() {
    if ! command -v "$1" &>/dev/null; then
        error "Required tool not found: $1"
        error "Install with: sudo apt install ${2:-$1}"
        exit 1
    fi
}

# ---- dependency check -------------------------------------------------------
check_dep v4l2-ctl v4l-utils
check_dep awk      gawk

# ---- discover V4L2 capture nodes -------------------------------------------
section "Scanning for V4L2 capture devices"

mapfile -t ALL_NODES < <(
    for node in /dev/video*; do
        [[ -c "$node" ]] || continue
        caps=$(v4l2-ctl --device="$node" --info 2>/dev/null | \
               grep -i "Device Caps" | head -1 || true)
        if echo "$caps" | grep -qi "video-capture"; then
            echo "$node"
        fi
    done
)

if [[ ${#ALL_NODES[@]} -eq 0 ]]; then
    warn "No V4L2 capture devices found.  Is your camera plugged in?"
    exit 0
fi

info "Found ${#ALL_NODES[@]} capture node(s): ${ALL_NODES[*]}"

# ---- per-device interactive setup ------------------------------------------

OUTPUT_YAML=""   # accumulates YAML snippets

for NODE in "${ALL_NODES[@]}"; do

    section "Device: $NODE"

    # -- stable by-id symlink if available -----------------------------------
    BYID=""
    for link in /dev/v4l/by-id/*; do
        [[ -L "$link" ]] || continue
        if [[ "$(realpath "$link")" == "$(realpath "$NODE")" ]]; then
            if [[ "$link" == *index0* ]]; then
                BYID="$link"
                break
            fi
        fi
    done
    [[ -n "$BYID" ]] && info "Stable by-id path: $BYID" || \
        warn "No stable by-id symlink found – using $NODE (may change on reboot)"
    DEVICE_PATH="${BYID:-$NODE}"

    # -- query capabilities --------------------------------------------------
    echo ""
    info "Querying formats (this may take a few seconds) …"
    RAW_CAPS=$(v4l2-ctl --device="$NODE" --list-formats-ext 2>/dev/null || true)

    if [[ -z "$RAW_CAPS" ]]; then
        warn "v4l2-ctl returned nothing for $NODE – skipping"
        continue
    fi

    # Parse: collect lines of the form  FMT | WIDTHxHEIGHT | FPS
    # State machine in awk
    declare -A RES_MAP   # res_key → "fmt|fps"
    declare -a RES_LIST  # ordered list of res_keys

    while IFS= read -r line; do
        line_stripped="${line#"${line%%[![:space:]]*}"}"    # ltrim
        # New format block  –  '[0]: 'MJPG' …'
        if [[ "$line_stripped" =~ ^\[.*\':.*\' ]]; then
            token=$(echo "$line_stripped" | grep -oP "'\K[A-Z0-9]+" | head -1 || true)
            case "$token" in
                MJPG|MJPEG)  CUR_FMT="MJPEG" ;;
                H264|AVC*)   CUR_FMT="H264"  ;;
                YUYV|YUY2|NV12|I420|YV12|BGR3|GREY) CUR_FMT="RAW" ;;
                *)            CUR_FMT=""      ;;
            esac
            continue
        fi
        # Resolution  –  'Size: Discrete 1280x720'
        if [[ "$line_stripped" =~ Size:[[:space:]]+Discrete[[:space:]]+([0-9]+)x([0-9]+) ]]; then
            CUR_W="${BASH_REMATCH[1]}"
            CUR_H="${BASH_REMATCH[2]}"
            continue
        fi
        # FPS  –  '(30.000 fps)'
        if [[ "$line_stripped" =~ \(([0-9]+)\.[0-9]+" fps)" ]] && \
           [[ -n "${CUR_FMT:-}" ]] && [[ -n "${CUR_W:-}" ]]; then
            FPS="${BASH_REMATCH[1]}"
            KEY="${CUR_W}x${CUR_H}"
            # Keep highest fps per resolution, prefer MJPEG > H264 > RAW
            if [[ -z "${RES_MAP[$KEY]+x}" ]]; then
                RES_MAP["$KEY"]="${CUR_FMT}|${FPS}"
                RES_LIST+=("$KEY")
            else
                OLD_FPS="${RES_MAP[$KEY]##*|}"
                if (( FPS > OLD_FPS )); then
                    RES_MAP["$KEY"]="${CUR_FMT}|${FPS}"
                fi
            fi
        fi
    done <<< "$RAW_CAPS"

    if [[ ${#RES_LIST[@]} -eq 0 ]]; then
        warn "No usable formats found for $NODE – skipping"
        continue
    fi

    # -- display capability table --------------------------------------------
    echo ""
    printf "  ${BOLD}%-4s  %-14s  %-8s  %-6s${RESET}\n" "#" "Resolution" "Format" "Max FPS"
    printf "  %-4s  %-14s  %-8s  %-6s\n"    "---" "-----------" "------" "-------"
    declare -a RES_INDEXED=()
    IDX=0
    for KEY in "${RES_LIST[@]}"; do
        FMT="${RES_MAP[$KEY]%%|*}"
        FPS="${RES_MAP[$KEY]##*|}"
        printf "  ${GREEN}%-4s${RESET}  %-14s  %-8s  %-6s\n" "$IDX" "$KEY" "$FMT" "${FPS} fps"
        RES_INDEXED+=("$KEY")
        (( IDX++ ))
    done

    # -- ask for friendly name -----------------------------------------------
    echo ""
    DEFAULT_NAME=$(basename "$NODE" | tr '/' '_')
    CAM_NAME=$(ask "Friendly name for $NODE (used as RTSP path)" "$DEFAULT_NAME")
    CAM_NAME="${CAM_NAME//[^a-zA-Z0-9_-]/_}"   # sanitise

    # -- choose encoder backend ----------------------------------------------
    echo ""
    info "Encoder backends:"
    echo "  0) mjpeg          – native MJPEG (zero CPU, best for MJPEG cameras)"
    echo "  1) h264_software  – software x264 (universal, any Linux)"
    echo "  2) h264_v4l2m2m   – hardware V4L2 M2M (Raspberry Pi / Rockchip)"
    echo "  3) h264_nvv4l2    – NVIDIA nvv4l2h264enc (Jetson / Orin)"
    echo "  4) h264_native    – camera outputs H.264 natively"
    ENC_CHOICE=$(ask "Choose encoder [0-4]" "0")
    case "$ENC_CHOICE" in
        1) ENCODER="h264_software" ;;
        2) ENCODER="h264_v4l2m2m" ;;
        3) ENCODER="h264_nvv4l2"  ;;
        4) ENCODER="h264_native"  ;;
        *) ENCODER="mjpeg"        ;;
    esac
    ok "Encoder: $ENCODER"

    # -- pick HIGH / MEDIUM / LOW --------------------------------------------
    pick_profile() {
        local LABEL="$1"
        echo ""
        info "Select resolution for ${BOLD}$LABEL${RESET} quality:"
        IDX=0
        for KEY in "${RES_INDEXED[@]}"; do
            FMT="${RES_MAP[$KEY]%%|*}"
            FPS="${RES_MAP[$KEY]##*|}"
            printf "  ${GREEN}%-4s${RESET}  %-14s  %-8s  %s fps\n" "$IDX" "$KEY" "$FMT" "$FPS"
            (( IDX++ ))
        done
        local DEF_IDX="$2"
        local CHOICE
        CHOICE=$(ask "Index for $LABEL" "$DEF_IDX")
        # validate
        if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || (( CHOICE >= ${#RES_INDEXED[@]} )); then
            warn "Invalid choice, using $DEF_IDX"
            CHOICE="$DEF_IDX"
        fi
        local KEY="${RES_INDEXED[$CHOICE]}"
        local W="${KEY%%x*}"
        local H="${KEY##*x}"
        local FPS="${RES_MAP[$KEY]##*|}"
        echo "$W $H $FPS"
    }

    # Suggest sensible defaults: highest res for HIGH, mid for MEDIUM, lowest for LOW
    TOTAL=${#RES_INDEXED[@]}
    DEF_HIGH=0
    DEF_MED=$(( TOTAL / 2 ))
    DEF_LOW=$(( TOTAL - 1 ))

    read -r HIGH_W HIGH_H HIGH_FPS <<< "$(pick_profile HIGH "$DEF_HIGH")"
    read -r MED_W  MED_H  MED_FPS  <<< "$(pick_profile MEDIUM "$DEF_MED")"
    read -r LOW_W  LOW_H  LOW_FPS  <<< "$(pick_profile LOW "$DEF_LOW")"

    # -- bitrate / quality questions -----------------------------------------
    if [[ "$ENCODER" == "mjpeg" ]]; then
        HIGH_QUALITY=$(ask "MJPEG quality for HIGH (0-100)"   "90")
        MED_QUALITY=$(ask  "MJPEG quality for MEDIUM (0-100)" "80")
        LOW_QUALITY=$(ask  "MJPEG quality for LOW (0-100)"    "65")
    else
        HIGH_BR=$(ask "Bitrate kbps for HIGH"   "4000")
        MED_BR=$(ask  "Bitrate kbps for MEDIUM" "2000")
        LOW_BR=$(ask  "Bitrate kbps for LOW"    "800")
    fi

    # -- build YAML snippet --------------------------------------------------
    if [[ "$ENCODER" == "mjpeg" ]]; then
        SNIPPET="
  - name: ${CAM_NAME}
    device: ${DEVICE_PATH}
    encoder: ${ENCODER}
    profiles:
      high:
        width:   ${HIGH_W}
        height:  ${HIGH_H}
        fps:     ${HIGH_FPS}
        quality: ${HIGH_QUALITY}
      medium:
        width:   ${MED_W}
        height:  ${MED_H}
        fps:     ${MED_FPS}
        quality: ${MED_QUALITY}
      low:
        width:   ${LOW_W}
        height:  ${LOW_H}
        fps:     ${LOW_FPS}
        quality: ${LOW_QUALITY}"
    else
        SNIPPET="
  - name: ${CAM_NAME}
    device: ${DEVICE_PATH}
    encoder: ${ENCODER}
    profiles:
      high:
        width:   ${HIGH_W}
        height:  ${HIGH_H}
        fps:     ${HIGH_FPS}
        bitrate: ${HIGH_BR}
      medium:
        width:   ${MED_W}
        height:  ${MED_H}
        fps:     ${MED_FPS}
        bitrate: ${MED_BR}
      low:
        width:   ${LOW_W}
        height:  ${LOW_H}
        fps:     ${LOW_FPS}
        bitrate: ${LOW_BR}"
    fi

    OUTPUT_YAML+="$SNIPPET"
    ok "Camera '${CAM_NAME}' configured."

    unset RES_MAP RES_LIST RES_INDEXED CUR_FMT CUR_W CUR_H
    declare -A RES_MAP
    declare -a RES_LIST RES_INDEXED

done  # for NODE

# ---- write output ----------------------------------------------------------
section "Output"

if [[ -z "$OUTPUT_YAML" ]]; then
    warn "Nothing to write."
    exit 0
fi

HEADER='# Generated by setup_camera.sh
# Paste the "cameras:" section below into your cameras.yaml
cameras:'

echo ""
echo -e "${BOLD}Generated cameras.yaml snippet:${RESET}"
echo "───────────────────────────────────────────"
echo -e "${HEADER}${OUTPUT_YAML}"
echo "───────────────────────────────────────────"

# Offer to write to file
OUTFILE=$(ask "Save to file (leave blank to skip)" "")
if [[ -n "$OUTFILE" ]]; then
    printf '%s%s\n' "$HEADER" "$OUTPUT_YAML" > "$OUTFILE"
    ok "Written to: $OUTFILE"
fi

echo ""
ok "Done.  Update your cameras.yaml and run the streamer node."
