#!/bin/bash
# pilot-sync.sh — Full system scan → Baserow bot_context
# Runs on HOST (needs Docker socket + nvidia-smi)
# Usage: bash /opt/mora02/scripts/pilot-sync.sh

BASEROW_URL="http://mora02.local:8085"
BASEROW_TOKEN="${BASEROW_TOKEN:?BASEROW_TOKEN environment variable required}"
# Account credentials for the JWT login further down. They live in docker/.env,
# never in this file - load it first:  set -a; . /opt/mora02/docker/.env; set +a
export BASEROW_ACCOUNT_EMAIL="${BASEROW_ACCOUNT_EMAIL:?BASEROW_ACCOUNT_EMAIL environment variable required}"
export BASEROW_ACCOUNT_PASSWORD="${BASEROW_ACCOUNT_PASSWORD:?BASEROW_ACCOUNT_PASSWORD environment variable required}"
TABLE_CONTEXT=572
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
NOW_LOCAL=$(date '+%Y-%m-%d %H:%M')

echo "=== Pilot Sync @ $NOW_LOCAL ==="

# ── 1. SYSTEM ──
DISK_LINE=$(df -h /opt/mora02 | tail -1)
DISK_USED=$(echo "$DISK_LINE" | awk '{print $3}')
DISK_TOTAL=$(echo "$DISK_LINE" | awk '{print $2}')
DISK_PCT=$(echo "$DISK_LINE" | awk '{print $5}')
RAM_TOTAL=$(free -h | awk 'NR==2{print $2}')
RAM_USED=$(free -h | awk 'NR==2{print $3}')
UPTIME=$(uptime -p)
CONTAINER_COUNT=$(docker ps --format '{{.Names}}' | wc -l)

OUT="# Mora02 System Status\n**Synced:** $NOW_LOCAL\n\n"
OUT+="## System\n| Key | Value |\n|-----|-------|\n"
OUT+="| Disk | $DISK_USED / $DISK_TOTAL ($DISK_PCT) |\n"
OUT+="| RAM | $RAM_USED / $RAM_TOTAL |\n"
OUT+="| Uptime | $UPTIME |\n"
OUT+="| Containers | $CONTAINER_COUNT running |\n\n"

# ── 2. GPU & VRAM ──
GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null || echo "?")
VRAM_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null || echo "0")
VRAM_TOTAL=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null || echo "0")
VRAM_FREE=$((VRAM_TOTAL - VRAM_USED))
GPU_TEMP=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader 2>/dev/null || echo "?")
GPU_POWER=$(nvidia-smi --query-gpu=power.draw --format=csv,noheader,nounits 2>/dev/null || echo "?")
DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null || echo "?")
PERSIST=$(nvidia-smi --query-gpu=persistence_mode --format=csv,noheader 2>/dev/null || echo "?")

OUT+="## GPU ($GPU_NAME)\n| Key | Value |\n|-----|-------|\n"
OUT+="| VRAM | ${VRAM_USED} / ${VRAM_TOTAL} MiB (${VRAM_FREE} free) |\n"
OUT+="| Temp | ${GPU_TEMP}C |\n"
OUT+="| Power | ${GPU_POWER}W |\n"
OUT+="| Driver | ${DRIVER} |\n"
OUT+="| Persistence | ${PERSIST} |\n\n"

OUT+="### VRAM per Process\n| Process | VRAM (MiB) |\n|---------|------|\n"
while IFS=',' read -r PNAME PMEM; do
    [ -z "$PNAME" ] && continue
    PNAME=$(echo "$PNAME" | xargs)
    PMEM=$(echo "$PMEM" | xargs)
    SHORT=$(basename "$PNAME" 2>/dev/null || echo "$PNAME")
    OUT+="| $SHORT | $PMEM |\n"
done < <(nvidia-smi --query-compute-apps=process_name,used_memory --format=csv,noheader,nounits 2>/dev/null)
OUT+="\n"

# ── 3. LLM STATUS ──
LLM_MODEL="unknown"
LLM_STATUS="down"
if curl -s --max-time 3 http://localhost:8080/health 2>/dev/null | grep -q "ok"; then
    LLM_STATUS="running"
    # Get model from container env or logs
    LLM_MODEL=$(docker inspect llama-server --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
        | grep LLAMA_ARG_MODEL | sed 's|.*=/models/||' || echo "?")
    [ -z "$LLM_MODEL" ] && LLM_MODEL="?"
fi

OUT+="## LLM\n| Key | Value |\n|-----|-------|\n"
OUT+="| Model | $LLM_MODEL |\n"
OUT+="| Status | $LLM_STATUS |\n"
OUT+="| Port | 8080 (llama-server) |\n\n"

# ── 4. CONTAINER & PORTS ──
OUT+="## Ports & Container\n| Container | Port | Image |\n|-----------|------|-------|\n"
while IFS='|' read -r CNAME CPORTS CIMAGE; do
    EXT_PORT=$(echo "$CPORTS" | grep -oP '0\.0\.0\.0:\K[0-9]+' | head -1)
    [ -z "$EXT_PORT" ] && EXT_PORT="internal"
    SHORT_IMAGE=$(echo "$CIMAGE" | sed 's|.*/||' | cut -c1-40)
    OUT+="| $CNAME | $EXT_PORT | $SHORT_IMAGE |\n"
done < <(docker ps --format '{{.Names}}|{{.Ports}}|{{.Image}}' | sort)

# Stopped
STOPPED=$(docker ps -a --filter "status=exited" --format '{{.Names}}' 2>/dev/null)
if [ -n "$STOPPED" ]; then
    OUT+="\n### Stopped\n"
    while IFS= read -r S; do
        OUT+="- $S\n"
    done <<< "$STOPPED"
fi
OUT+="\n"

# ── 5. BACKUP ──
# The Borg repository path belongs to this machine, not to the application, so
# it comes from the environment (docker/.env: BORG_REPO) instead of standing
# here. Unset means the section is skipped: a clone on another machine reports
# no backup rather than failing against a path that does not exist there.
# ADR-025, clone test - the file stays portable, the machine-specific value moves.
if [ -n "${BORG_REPO:-}" ]; then
    OUT+="## Backup\n"
    LAST_BACKUP=$(sudo borg list "$BORG_REPO" --last 1 --format '{name} {time}' 2>/dev/null || echo "unavailable")
    OUT+="Last: $LAST_BACKUP\n\n"
fi

# ── 6. CRONTABS ──
CRONTAB_CONTENT=$(crontab -l 2>/dev/null | grep -v '^#' | grep -v '^$')
if [ -n "$CRONTAB_CONTENT" ]; then
    OUT+="## Crontabs\n\`\`\`\n$CRONTAB_CONTENT\n\`\`\`\n\n"
fi

# ── 7. BASEROW TABLES ──
OUT+="## Baserow Tables\n"
BTABLES=$(python3 -c "
import requests, json, os
r = requests.post('$BASEROW_URL/api/user/token-auth/', json={'email':os.environ['BASEROW_ACCOUNT_EMAIL'],'password':os.environ['BASEROW_ACCOUNT_PASSWORD']})
jwt = r.json().get('access_token','')
h = {'Authorization': f'JWT {jwt}'}
apps = requests.get('$BASEROW_URL/api/applications/', headers=h).json()
for app in apps:
    if app.get('type') == 'database':
        for t in app.get('tables', []):
            print(f'| {app[\"name\"]} | {t[\"name\"]} | {t[\"id\"]} |')
" 2>/dev/null)
if [ -n "$BTABLES" ]; then
    OUT+="| Database | Table | ID |\n|----------|-------|----|\n$BTABLES\n"
else
    OUT+="Could not retrieve tables.\n"
fi

# ══════════════════════════════════════════
# WRITE TO BASEROW
# ══════════════════════════════════════════
upsert_context() {
    local KEY="$1"
    local VALUE="$2"
    ROW_ID=$(curl -s -H "Authorization: Token $BASEROW_TOKEN" \
        "$BASEROW_URL/api/database/rows/table/$TABLE_CONTEXT/?user_field_names=true&size=50" \
        | python3 -c "
import sys, json
data = json.load(sys.stdin)
for r in data.get('results', []):
    if r.get('key') == '$KEY':
        print(r['id'])
        break
" 2>/dev/null)

    ESCAPED=$(echo "$VALUE" | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read()))')
    if [ -n "$ROW_ID" ] && [ "$ROW_ID" != "" ]; then
        curl -s -X PATCH -H "Authorization: Token $BASEROW_TOKEN" -H "Content-Type: application/json" \
            "$BASEROW_URL/api/database/rows/table/$TABLE_CONTEXT/$ROW_ID/?user_field_names=true" \
            -d "{\"value\": $ESCAPED, \"updated_at\": \"$NOW\"}" > /dev/null
        echo "  Updated: $KEY"
    else
        curl -s -X POST -H "Authorization: Token $BASEROW_TOKEN" -H "Content-Type: application/json" \
            "$BASEROW_URL/api/database/rows/table/$TABLE_CONTEXT/?user_field_names=true" \
            -d "{\"key\": \"$KEY\", \"value\": $ESCAPED, \"updated_at\": \"$NOW\"}" > /dev/null
        echo "  Created: $KEY"
    fi
}

echo "Writing to Baserow..."
upsert_context "system_info" "$(echo -e "$OUT")"
upsert_context "last_sync" "$NOW"

echo ""
echo "=== Done ==="
echo "  $CONTAINER_COUNT containers | VRAM ${VRAM_USED}/${VRAM_TOTAL} MiB | LLM: $LLM_MODEL"
