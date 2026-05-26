"""Read-only THSR train schedule search.

Usage:
    uv run python -m thsr_ticket.search_cli \
        --from Taipei --to Taichung --date 2026-06-05 --time 17:30 --adult 2

This calls THSR's search endpoint (the same first step as the booking flow)
to fetch the list of trains for a given date and time window, then prints
them. It does NOT submit any confirmation request — no reservation is
created.
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import List

import yaml

from thsr_ticket.configs.common import AVAILABLE_TIME_TABLE
from thsr_ticket.configs.web.enums import StationMapping
from thsr_ticket.configs.web.param_schema import Train
from thsr_ticket.controller.search_train_flow import SearchTrainFlow
from thsr_ticket.remote.http_request import HTTPRequest
from thsr_ticket.view_model.avail_trains import AvailTrains

logger = logging.getLogger("thsr_ticket.search_cli")


class _ReadOnlySearchTrainFlow(SearchTrainFlow):
    """SearchTrainFlow that lets the caller override the outbound time slot.

    The parent class hardcodes `_default_time()` to '600A' because the
    booking flow always searches by train ID (where the time is ignored).
    For read-only schedule queries we want TIME-based search, so the slot
    matters.
    """

    def __init__(self, *args, outbound_time: str, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._outbound_time_override = outbound_time

    def _default_time(self) -> str:  # type: ignore[override]
        return self._outbound_time_override


def parse_time_to_thsr(value: str) -> str:
    """Accept '530P' (THSR slot) or 'HH:MM' (24h) and return a valid THSR slot."""
    if value in AVAILABLE_TIME_TABLE:
        return value
    if ":" not in value:
        raise ValueError(
            f"Invalid time {value!r}. Use HH:MM (e.g. 17:30) or a THSR slot (e.g. 530P)."
        )
    hh, mm = value.split(":", 1)
    try:
        hour, minute = int(hh), int(mm)
    except ValueError as exc:
        raise ValueError(f"Cannot parse {value!r} as HH:MM") from exc

    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError(f"Hour/minute out of range in {value!r}")

    bucket = 0 if minute < 30 else 30

    if hour == 0:
        code = "1201A" if bucket == 0 else "1230A"
    elif hour == 12:
        code = "1200N" if bucket == 0 else "1230P"
    else:
        period = "A" if hour < 12 else "P"
        h12 = hour if hour < 12 else hour - 12
        code = f"{h12}{'00' if bucket == 0 else '30'}{period}"

    if code not in AVAILABLE_TIME_TABLE:
        raise ValueError(
            f"{value} maps to {code}, which is not a valid THSR time slot. "
            "Earliest available is 600A (06:00)."
        )
    return code


def load_captcha_config() -> dict:
    try:
        with open("config.yaml", "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return data.get("captcha", {})
    except FileNotFoundError:
        logger.warning("config.yaml not found; using default captcha settings.")
        return {}


def search(
    from_station: str,
    to_station: str,
    date: str,
    time_code: str,
    adult: int,
) -> List[Train]:
    ticket_config = {
        "start_station": from_station,
        "dest_station": to_station,
        "outbound_date": date,
        "ticket_amount": {"adult": adult},
        "trip_type": "one-way",
        "seat_preference": "none",
    }
    captcha_config = load_captcha_config()
    flow = _ReadOnlySearchTrainFlow(
        client=HTTPRequest(),
        ticket_config=ticket_config,
        captcha_config=captcha_config,
        outbound_time=time_code,
    )
    resp, _ = flow.run()
    return AvailTrains().parse(resp.content)


def _fmt(value: str) -> str:
    return value.strip() or "--"


def print_results(
    trains: List[Train],
    from_station: str,
    to_station: str,
    date: str,
    time_code: str,
) -> None:
    print(
        f"\nTHSR {from_station} -> {to_station} on {date} (from slot {time_code})\n"
    )
    print(f"{'Train':>6}  {'Depart':>6}  {'Arrive':>6}  {'Duration':>8}  Discount")
    print("-" * 60)
    for t in trains:
        print(
            f"{t.id:>6}  {_fmt(t.depart):>6}  {_fmt(t.arrive):>6}  "
            f"{_fmt(t.travel_time):>8}  {t.discount_str}"
        )

    fastest = min(trains, key=lambda t: t.travel_time or "99:99")
    print(
        f"\nShortest travel time: Train {fastest.id} — "
        f"{_fmt(fastest.depart)} -> {_fmt(fastest.arrive)} "
        f"({_fmt(fastest.travel_time)})"
    )


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )

    parser = argparse.ArgumentParser(
        description="THSR read-only train schedule search (does NOT make a reservation).",
    )
    parser.add_argument(
        "--from", dest="from_station", required=True,
        help="Origin station (e.g. Taipei). See StationMapping for valid names.",
    )
    parser.add_argument(
        "--to", dest="to_station", required=True,
        help="Destination station (e.g. Taichung).",
    )
    parser.add_argument(
        "--date", required=True, help="Outbound date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--time", default="06:00",
        help="Earliest departure time. HH:MM (24h) or THSR slot like 530P. Default 06:00.",
    )
    parser.add_argument(
        "--adult", type=int, default=1, help="Number of adult tickets (default 1).",
    )
    args = parser.parse_args()

    valid_stations = {s.name for s in StationMapping}
    for flag, val in [("--from", args.from_station), ("--to", args.to_station)]:
        if val not in valid_stations:
            sys.stderr.write(
                f"Unknown station {val!r} for {flag}. Valid: "
                f"{', '.join(sorted(valid_stations))}\n"
            )
            return 1

    try:
        time_code = parse_time_to_thsr(args.time)
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1

    trains = search(
        args.from_station, args.to_station, args.date, time_code, args.adult,
    )
    if not trains:
        sys.stderr.write(
            "No trains parsed. Possible causes: CAPTCHA failure, date out of range, "
            "or THSR returned an error. Check debug_dumps/ for the raw response.\n"
        )
        return 2

    print_results(
        trains, args.from_station, args.to_station, args.date, time_code,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
