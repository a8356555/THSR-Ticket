# THSR-Ticket Progress

> Last updated: 2026-07-23

## Completed

- [x] Three-phase booking system (Plan / Buy / Manage)
- [x] CAPTCHA solving: Gemini Vision API, ddddocr OCR, Hybrid
- [x] Pydantic config validation
- [x] JSON-based state persistence (tobuy.json, reservations.json)
- [x] onnxruntime version constraint for Intel Mac
- [x] Suppress FutureWarnings and Gemini deprecation warnings
- [x] 車次查詢 (train schedule query) — `search_cli` read-only search + `book-thsr` skill (commit 41af6ed)
- [x] Remove daily booking GitHub Action workflow (commit 9acd09c) — replaced by local `hourly_booking.py`
- [x] curl-cffi Chrome TLS impersonation — resolves local Akamai bot-detection timeouts
- [x] 2026-07-23: config.yaml set for 8/14 Taipei→Taichung (candidates 1245 @17:51, 149 @17:31; both sold out, hunting refunds) + 8/17 Taichung→Taipei (300 @06:56), 1 adult each
- [x] New skill `finding-thsr-train-ids` — find train IDs for sold-out trains via official timetable PDF (search_cli only shows trains with seats)
- [x] GREEN-test of `finding-thsr-train-ids` passed (subagent found test train 157 correctly); patched skill per findings: PDF page order varies (check 南下/北上 header, not position), prefer `pdftotext -layout` over image Read, relative attachment links need domain prefix, empty dots column = daily train
- [x] Installed `[ocr]` extra (`uv sync --extra ocr`) — .venv rebuild had dropped ddddocr, forcing HYBRID solver into Gemini-only fallback

## In Progress

- [ ] 8/14 + 8/17 booking run — user restarts bot (`pkill -f hourly_booking.py` then relaunch `uv run python hourly_booking.py --stop-when-complete`) so the new process picks up ddddocr and uses OCR-first; retries every 10 min until all three targets held

## Backlog

- (empty)

## Notes

- THSR website (`irs.thsrc.com.tw`) is behind Akamai CDN; `curl-cffi` with `impersonate="chrome131"` required — plain curl/requests timeout
- search_cli lists only trains with remaining seats; sold-out ≠ nonexistent (see `finding-thsr-train-ids` skill)
- Official timetable PDF (effective 2026-02-02): southbound 1xx fast trains depart Taipei hourly at :31, 2xx at :51; 1245 is a restricted-days train (runs Fridays)
- phone_number in .env is optional (`confirm_ticket_flow.py:68` only sets it if present)
