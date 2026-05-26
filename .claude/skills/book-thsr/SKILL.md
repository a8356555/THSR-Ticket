---
name: book-thsr
description: Use whenever the user wants to book Taiwan High Speed Rail (THSR) tickets through this repo's hourly_booking.py bot. Triggers on "幫我訂高鐵 / 訂票 / book THSR / 改高鐵設定 / 重新訂 X" and similar — both when the user already knows the train IDs they want AND when they describe criteria (date, time window, "最快的兩班", etc.) and need help discovering candidates first. Handles config.yaml update, pre-flight checks, stale-state cleanup, and tells the user the exact command to start the bot.
---

# book-thsr

End-to-end booking setup for this repo. After invoking, the user should be one `uv run python hourly_booking.py` away from booking.

## What this skill does

1. Collects intent (train IDs explicitly OR criteria → use `search_cli` to discover)
2. Modifies `config.yaml`
3. Runs pre-flight checks (running instance, config validity, secrets, stale state)
4. Prints the exact start command for `hourly_booking.py`

## Required inputs (ask if missing)

- **route**: `start_station`, `dest_station` (English names: Nangang, Taipei, Banqiao, Taoyuan, Hsinchu, Miaoli, Taichung, Changhua, Yunlin, Chiayi, Tainan, Zuouing)
- **date(s)**: `YYYY-MM-DD` list. Convert relative dates ("下禮拜五") to absolute first; use the current date from memory if available.
- **ticket counts**: at least `adult`. Add child/disabled/elder/college only if mentioned.
- **candidates**: either explicit train IDs in priority order, OR criteria (fastest, departure time window, etc.).

## Workflow

### Step 1 — Resolve candidates

If user gave explicit train IDs → skip to Step 2.

Otherwise call the read-only search CLI (no reservation is made):

```bash
uv run python -m thsr_ticket.search_cli \
    --from <Origin> --to <Dest> --date <YYYY-MM-DD> --time <HH:MM> --adult <N>
```

Show the train list. Ask the user to pick 2–4 candidates in priority order. Wait for explicit confirmation before editing config.

Time arg accepts `HH:MM` (24h) or raw THSR slot like `530P`. The CLI maps `17:30 → 530P`, `06:00 → 600A`, `12:00 → 1200N`.

### Step 2 — Modify config.yaml

Default behavior: replace the existing single ticket entry under `tickets:`. If there are multiple existing entries, ask the user whether to replace, add, or modify a specific one.

Required ticket fields:
```yaml
- name: "<Descriptive name>"
  start_station: "<English>"
  dest_station: "<English>"
  dates: ["YYYY-MM-DD", ...]
  candidates: ["<train_id>", ...]  # priority order
  ticket_amount:
    adult: <int>
  car_class: "standard"
  trip_type: "one-way"
  seat_preference: "none"
```

### Step 3 — Pre-flight checks

Run in parallel:

**(a) No running instance**
```bash
pgrep -fl hourly_booking.py || echo "OK: no instance"
```
If one is running, tell the user. Ask before killing (`pkill -f hourly_booking.py`).

**(b) Config validates against schema**
```bash
uv run python -c "import yaml; from thsr_ticket.configs.config_schema import AppConfig; AppConfig(**(yaml.safe_load(open('config.yaml')) or {})); print('OK')"
```

**(c) `.env` has required secrets**
```bash
grep -E '^(GEMINI_API_KEY|personal_identification|phone_number|email)=' .env | wc -l
```
Should be 4. If `GEMINI_API_KEY` is blank, that's only OK when `captcha.method: "OCR"`.

**(d) Stale-state summary** (informational; planner auto-purges)
```bash
uv run python - <<'PY'
import json, datetime
today = datetime.date.today().isoformat()
try:
    tobuy = json.load(open('tobuy.json'))
except (FileNotFoundError, json.JSONDecodeError):
    tobuy = []
try:
    res = json.load(open('reservations.json'))
except (FileNotFoundError, json.JSONDecodeError):
    res = []
stale_tobuy = [t for t in tobuy if t.get('date', '') < today]
stale_res = [r for r in res if r.get('request', {}).get('date', '') < today]
print(f"tobuy: {len(tobuy)} total, {len(stale_tobuy)} stale (auto-purged on next plan)")
print(f"reservations: {len(res)} total, {len(stale_res)} stale")
PY
```

**Cleanup decision tree**:
- Stale `tobuy.json` entries → no action; planner removes them on next run. Just inform.
- Stale `reservations.json` entries → ask the user before touching. These should normally be removed by `manager` after the trip date, but if they linger they're harmless (just noise).
- If the user explicitly asks to "clean state" → only zero out `tobuy.json` to `[]` and `reservations.json` to `[]` after confirmation; never delete the files.

### Step 4 — Print the start command

Recommend `--stop-when-complete` by default (fire-and-forget; bot exits once all candidates are held). Drop the flag only if the user wants to keep retrying past completion (e.g. for round-trip rebooking ladders).

```
Ready. Start the bot with:

  # Foreground (Ctrl+C to stop, auto-exits when all targets held):
  uv run python hourly_booking.py --stop-when-complete

  # Background fire-and-forget:
  nohup uv run python hourly_booking.py --stop-when-complete > /dev/null 2>&1 &
  tail -f hourly_booking.log

  # Manual stop (only needed without --stop-when-complete):
  pkill -f hourly_booking.py

Target: <candidates> for <date(s)>, <route>, <N> adult(s).
Schedule: first run is immediate; then every 10 min on :01/:11/:21/:31/:41/:51.
```

## Guardrails

- **Do not start** `hourly_booking.py` yourself. It is a long-running process the user must own.
- **Do not edit** `reservations.json` directly. The `manager` phase handles re-booking near payment deadlines.
- **Date sanity**: THSR opens booking 27 days in advance (`DAYS_BEFORE_BOOKING_AVAILABLE` in `thsr_ticket/configs/common.py`). If target date is >27 days out, mention that buyer attempts will fail until the window opens, but planner will still queue them.
- **Multiple tickets**: this skill defaults to single-trip setup. If user wants round-trip or multiple legs, ask whether to add additional `tickets:` entries vs replace.
- **Past dates**: refuse and ask for a future date.

## Output shape

End with:
1. A diff summary of what changed in `config.yaml`.
2. The pre-flight check results (✅/⚠️/❌ per check).
3. The start command block.
