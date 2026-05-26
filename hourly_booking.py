"""
Hourly booking scheduler — runs every 10 minutes (:01, :11, :21, :31, :41, :51).

Usage:
    uv run python hourly_booking.py
    uv run python hourly_booking.py --stop-when-complete
    nohup uv run python hourly_booking.py --stop-when-complete &
"""

import argparse
import json
import logging
import signal
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Set

import yaml

RUN_MINUTES = list(range(1, 60, 10))  # 01, 11, 21, 31, 41, 51
PROJECT_ROOT = Path(__file__).parent
RESERVATIONS_PATH = PROJECT_ROOT / "reservations.json"
CONFIG_PATH = PROJECT_ROOT / "config.yaml"

_shutdown_event = threading.Event()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(
            PROJECT_ROOT / "hourly_booking.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("hourly_booking")


def _handle_signal(signum, _frame):
    logger.info("Received signal %d, shutting down gracefully...", signum)
    _shutdown_event.set()


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT, _handle_signal)


def load_ticket_config() -> list:
    """Load ticket configs from config.yaml."""
    if not CONFIG_PATH.exists():
        return []
    try:
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        return data.get("tickets", [])
    except yaml.YAMLError:
        return []


def get_target_trains() -> Set[str]:
    """Derive target trains from config.yaml candidates."""
    targets = set()
    for ticket in load_ticket_config():
        for c in ticket.get("candidates", []):
            targets.add(str(c))
    return targets


def log_ticket_info() -> None:
    """Log target ticket details from config."""
    for t in load_ticket_config():
        candidates = ", ".join(t.get("candidates", []))
        amounts = t.get("ticket_amount", {})
        amount_parts = [f"{k}={v}" for k, v in amounts.items() if v]
        logger.info(
            "  [%s] %s -> %s | %s | candidates: %s | %s | %s",
            t.get("name", "?"),
            t.get("start_station"),
            t.get("dest_station"),
            ", ".join(t.get("dates", [])),
            candidates,
            ", ".join(amount_parts),
            t.get("car_class", ""),
        )


def get_booked_trains() -> Set[str]:
    """Return set of train_ids currently in reservations.json."""
    if not RESERVATIONS_PATH.exists():
        return set()
    try:
        data = json.loads(RESERVATIONS_PATH.read_text(encoding="utf-8"))
        return {r["train_id"] for r in data if r.get("train_id")}
    except (json.JSONDecodeError, KeyError):
        return set()


def log_booking_status(target_trains: Set[str]) -> None:
    """Log current booking status vs target trains."""
    booked = get_booked_trains()
    held = target_trains & booked
    pending = target_trains - booked

    if held:
        logger.info("Held:    %s", ", ".join(sorted(held)))
    if pending:
        logger.info("Pending: %s", ", ".join(sorted(pending)))


def next_run_time(now: datetime) -> datetime:
    """Calculate the next :02, :17, or :32 slot."""
    for m in RUN_MINUTES:
        candidate = now.replace(minute=m, second=0, microsecond=0)
        if candidate > now:
            return candidate
    next_hour = (now + timedelta(hours=1)).replace(
        minute=RUN_MINUTES[0], second=0, microsecond=0
    )
    return next_hour


def run_booking() -> None:
    """Execute the booking bot via subprocess."""
    logger.info("--- Starting booking run ---")
    result = subprocess.run(
        [sys.executable, "-m", "thsr_ticket.main", "--mode", "auto"],
        cwd=PROJECT_ROOT,
    )
    if result.returncode != 0:
        logger.warning("Booking exited with code %d", result.returncode)
    else:
        logger.info("Booking run completed successfully")


def all_targets_held(target_trains: Set[str]) -> bool:
    """True iff every candidate train ID is present in reservations.json."""
    return bool(target_trains) and target_trains <= get_booked_trains()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Hourly THSR booking scheduler.",
    )
    parser.add_argument(
        "--stop-when-complete",
        action="store_true",
        help=(
            "Exit after all candidate trains in config.yaml are reserved. "
            "Otherwise run forever until interrupted."
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    target_trains = get_target_trains()
    if not target_trains:
        logger.error("No candidate trains found in config.yaml. Exiting.")
        return

    logger.info("=" * 50)
    logger.info("Hourly booking scheduler started")
    logger.info("Target trains: %s (from config.yaml)", ", ".join(sorted(target_trains)))
    if args.stop_when_complete:
        logger.info("Auto-stop enabled: will exit when all targets are held.")
    minutes_str = ", ".join(f":{m:02d}" for m in RUN_MINUTES)
    logger.info("Schedule: %s", minutes_str)
    logger.info("-" * 50)
    log_ticket_info()
    logger.info("=" * 50)

    log_booking_status(target_trains)

    # Run immediately on startup
    run_booking()
    log_booking_status(target_trains)

    if args.stop_when_complete and all_targets_held(target_trains):
        logger.info(
            "All targets held: %s. Exiting.", ", ".join(sorted(target_trains))
        )
        return

    while not _shutdown_event.is_set():
        now = datetime.now()
        target = next_run_time(now)
        wait_seconds = max(0, (target - now).total_seconds())

        logger.info("Next run at %s (in %.0fs)", target.strftime("%H:%M:%S"), wait_seconds)

        if _shutdown_event.wait(timeout=wait_seconds):
            break

        try:
            run_booking()
        except Exception:
            logger.exception("Booking run failed unexpectedly")
            continue

        try:
            log_booking_status(target_trains)
        except Exception:
            logger.exception("Failed to check status, continuing...")

        if args.stop_when_complete and all_targets_held(target_trains):
            logger.info(
                "All targets held: %s. Exiting.",
                ", ".join(sorted(target_trains)),
            )
            return

    logger.info("Scheduler shut down.")


if __name__ == "__main__":
    main()
