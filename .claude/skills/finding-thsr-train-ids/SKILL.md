---
name: finding-thsr-train-ids
description: Use when a THSR train ID is needed for a specific departure time but search_cli doesn't list it — e.g. the user names a time (「17:51 那班」) missing from search results, a candidate train may be sold out, or you need to verify a train runs on the target date. Symptoms - unexplained gap in search results around the target time; user insists a train exists that you can't find.
---

# Finding THSR Train IDs (including sold-out trains)

## Overview

`search_cli` only returns trains that **still have seats**. A train missing from results may be SOLD OUT, not nonexistent. Never conclude 「該班次不存在」 from search results alone — popular slots (Friday evening southbound, Monday morning northbound) sell out weeks ahead. The official timetable PDF is the source of truth for train IDs.

## Steps

1. **Search availability first** (read-only, no reservation made):
   ```bash
   uv run python -m thsr_ticket.search_cli --from <Origin> --to <Dest> --date YYYY-MM-DD --time HH:MM --adult 1
   ```
   Target time appears → done. Valid slots start at `600A` (06:00); `HH:MM` before that is rejected.

2. **Sold-out signal**: rerun the search for a nearer date with the same weekday. A large gap (e.g. nothing between 17:00–21:40 on a Friday) means sold out, not nonexistent.

3. **Get the official timetable PDF**:
   - WebFetch `https://www.thsrc.com.tw/ArticleContent/a3b630bb-1066-4352-a1ef-58c7b4e8ef7c` (時刻表與票價查詢) asking for the current timetable PDF link, or WebSearch 「高鐵時刻表 PDF thsrc」. The attachment id changes every schedule revision — do not reuse a hardcoded URL. The returned link is usually **relative** (`/Attachment/Download?...`) — prepend `https://www.thsrc.com.tw`.
   - WebFetch the PDF URL. The model's answer may quote misleading paths from PDF metadata — trust only the bracketed note `[Binary content ... saved to .../tool-results/webfetch-*.pdf]` for the local path.
   - The PDF has one page per direction (南下 southbound / 北上 northbound) but the **order varies between revisions** — identify by the page header, not position.

4. **Extract the train row** — prefer text extraction over image reading (the dots column is at the legibility limit when rendered):
   ```bash
   pdftotext -layout <saved>.pdf - | grep '<HH:MM>'
   ```
   Fallback: `Read` the PDF with `pages: 1-2` and scan visually. In the matched row, the leftmost value is the train ID; each direction page has two side-by-side panels (early/late trains) plus fare tables. Check the weekday dots column (一二三四五六日): dots (`●`) = runs **only on marked days**; empty = runs daily (per the PDF legend 「其餘車次每日行駛」). Verify it covers the target date's weekday.

5. **Cross-check** (OCR of dense tables can drop rows):
   - `git log -p -- config.yaml` may show train IDs booked before for the same route/time.
   - Southbound fast trains follow patterns (e.g. 1xx depart Taipei hourly at :31, 2xx at :51) — use to sanity-check a missing row.

## Common mistakes

- Concluding a train doesn't exist because search_cli omits it (it filters sold-out trains).
- Reusing a stale PDF attachment URL after THSR revises the schedule.
- Ignoring the day-restriction dots and queuing a train that doesn't run on the target date.
- Asking the user to double-check the time before checking the timetable yourself.
