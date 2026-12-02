import os
import sys
import time
from datetime import datetime, time as dtime
from typing import IO

from dotenv import load_dotenv

from db import is_clocked_in, is_clocked_out, record_clock_in, record_clock_out
from main import PROJECT_DIR, perform_attendance

LOG_FILE = PROJECT_DIR / "cron.log"
LOCK_FILE = PROJECT_DIR / ".scheduler.lock"
WEEKEND = (5, 6)  # Saturday, Sunday


def parse_time(val: str) -> dtime:
    h, m = val.strip().split(":")
    return dtime(int(h), int(m))


def is_truthy(val: str) -> bool:
    return val.lower() in ("1", "true", "yes")


def try_acquire_lock() -> IO[str] | None:
    """Exclusive non-blocking lock, released automatically when the process exits."""
    handle = open(LOCK_FILE, "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        handle.close()
        return None


def run_clock_in(today_is_workday: bool, current_time: dtime, clock_in_time: dtime) -> None:
    today = datetime.now().date()
    if is_clocked_in(today):
        print("  -> Sudah clock in hari ini", flush=True)
        return
    if not today_is_workday:
        print("  -> Weekend, skip clock in", flush=True)
        return
    if current_time < clock_in_time:
        print(f"  -> Belum waktunya clock in ({current_time.strftime('%H:%M')} < {clock_in_time})", flush=True)
        return
    print("  -> Clock in belum dilakukan, executing...", flush=True)
    if not perform_attendance("clock_in"):
        print("  -> Clock in FAILED", flush=True)
        return
    record_clock_in(today)
    print("  -> Clock in recorded!", flush=True)


def run_clock_out(today_is_workday: bool, current_time: dtime, clock_out_time: dtime) -> None:
    today = datetime.now().date()
    if is_clocked_out(today):
        print("  -> Sudah clock out hari ini", flush=True)
        return
    if not today_is_workday:
        print("  -> Weekend, skip clock out", flush=True)
        return
    if current_time < clock_out_time:
        print(f"  -> Belum waktunya clock out ({current_time.strftime('%H:%M')} < {clock_out_time})", flush=True)
        return
    print("  -> Clock out belum dilakukan, executing...", flush=True)
    if not perform_attendance("clock_out"):
        print("  -> Clock out FAILED", flush=True)
        return
    record_clock_out(today)
    print("  -> Clock out recorded!", flush=True)


def run_cycle() -> None:
    load_dotenv(PROJECT_DIR / ".env")
    clock_in_time = parse_time(os.environ.get("CLOCK_IN_TIME", "09:00"))
    clock_out_time = parse_time(os.environ.get("CLOCK_OUT_TIME", "18:00"))
    skip_weekends = is_truthy(os.environ.get("SKIP_WEEKENDS", "true"))
    now = datetime.now()
    today_is_workday = not (skip_weekends and now.weekday() in WEEKEND)

    print(f"\n[{now.strftime('%Y-%m-%d %H:%M:%S')}] Checking attendance...", flush=True)
    print(f"  Schedule: clock_in={clock_in_time}, clock_out={clock_out_time}", flush=True)

    run_clock_in(today_is_workday, now.time(), clock_in_time)
    run_clock_out(today_is_workday, now.time(), clock_out_time)


def run_once() -> None:
    lock = try_acquire_lock()
    if lock is None:
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] Another run is in progress, skipping", flush=True)
        return
    with lock:
        run_cycle()


def redirect_output_if_no_console() -> None:
    """pythonw.exe (used by Task Scheduler to avoid a cmd window) has no stdout; log to file instead."""
    if sys.stdout is not None:
        return
    log = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log


def main() -> None:
    load_dotenv(PROJECT_DIR / ".env")
    check_interval = int(os.environ.get("CHECK_INTERVAL_MINUTES", "15"))
    print("Talenta Auto Attendance Scheduler", flush=True)
    print(f"Check interval: {check_interval} minutes", flush=True)
    print("Press Ctrl+C to stop\n", flush=True)

    while True:
        try:
            run_once()
        except Exception as e:
            print(f"[error] {type(e).__name__}: {e}", flush=True)
        time.sleep(check_interval * 60)


if __name__ == "__main__":
    os.chdir(PROJECT_DIR)
    redirect_output_if_no_console()
    if len(sys.argv) > 1 and sys.argv[1] == "--once":
        run_once()
    else:
        main()
