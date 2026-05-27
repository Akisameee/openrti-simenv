from __future__ import annotations

import cProfile
import csv
import functools
import logging
import os
import pstats
from pathlib import Path
from typing import Any, Dict, Optional


CPROFILE_DIR_ENV = "SIMENV_CPROFILE_DIR"
CPROFILE_START_AFTER_INIT_ENV = "SIMENV_CPROFILE_START_AFTER_INIT"
CPROFILE_LIMIT_ENV = "SIMENV_CPROFILE_LIMIT"


class CProfileRecorder:
    fieldnames = [
        "function",
        "file",
        "line",
        "ncalls",
        "primitive_calls",
        "tottime",
        "percall_tottime",
        "cumtime",
        "percall_cumtime",
    ]

    def __init__(
        self,
        federate: Any,
        output_dir: Optional[str] = None,
        limit: int = 50,
        start_after_init: bool = True,
    ) -> None:
        self.federate = federate
        self.limit = limit
        self.active = not start_after_init
        self.profile = cProfile.Profile()
        self.output_dir = Path(output_dir or os.environ.get(CPROFILE_DIR_ENV, "tests/perf"))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in federate.name)
        self.csv_path = self.output_dir / f"{safe_name}.cprofile.csv"
        self.prof_path = self.output_dir / f"{safe_name}.prof"
        for stale_path in self.output_dir.glob(f"{safe_name}*.prof"):
            stale_path.unlink()
        for stale_path in self.output_dir.glob(f"{safe_name}*.cprofile.csv"):
            stale_path.unlink()
        if self.active:
            self.profile.enable()

    def enable(self) -> None:
        if not self.active:
            self.active = True
            self.profile.enable()

    def disable(self) -> None:
        if self.active:
            self.profile.disable()
            self.active = False

    def write(self) -> None:
        self.profile.dump_stats(self.prof_path)
        stats = pstats.Stats(self.profile)
        rows = []
        for (filename, line, function), stat in stats.stats.items():
            primitive_calls, total_calls, tottime, cumtime, _ = stat
            rows.append((
                tottime,
                cumtime,
                total_calls,
                primitive_calls,
                filename,
                line,
                function,
            ))
        rows.sort(key=lambda row: row[0], reverse=True)
        with self.csv_path.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=self.fieldnames)
            writer.writeheader()
            for tottime, cumtime, total_calls, primitive_calls, filename, line, function in rows[:self.limit]:
                writer.writerow({
                    "function": function,
                    "file": filename,
                    "line": line,
                    "ncalls": total_calls,
                    "primitive_calls": primitive_calls,
                    "tottime": tottime,
                    "percall_tottime": tottime / total_calls if total_calls else 0.0,
                    "cumtime": cumtime,
                    "percall_cumtime": cumtime / primitive_calls if primitive_calls else 0.0,
                })


def install_on_federate(
    federate: Any,
    output_dir: Optional[str] = None,
    limit: int = 50,
    start_after_init: bool = True,
) -> CProfileRecorder:
    recorder = CProfileRecorder(
        federate,
        output_dir=output_dir,
        limit=limit,
        start_after_init=start_after_init,
    )
    if start_after_init:
        wait_sync_point = federate.wait_sync_point

        @functools.wraps(wait_sync_point)
        def wrapped_wait_sync_point(*args: Any, **kwargs: Any) -> Any:
            result = wait_sync_point(*args, **kwargs)
            if args and args[0] == "InitComplete":
                recorder.enable()
            return result

        federate.wait_sync_point = wrapped_wait_sync_point
    return recorder


def profiled_federate_worker(cls: type, args: Any, kwargs: Dict[str, Any]) -> None:
    federate = None
    recorder = None

    def resign() -> None:
        if federate:
            try:
                federate.resign()
                logging.info("Resigned from federation")
            except Exception:
                logging.exception("Error occurred while resigning from federation")

    try:
        federate = cls(*args, **kwargs)
        output_dir = os.environ.get(CPROFILE_DIR_ENV, "tests/perf")
        start_after_init = os.environ.get(CPROFILE_START_AFTER_INIT_ENV, "1") == "1"
        limit = int(os.environ.get(CPROFILE_LIMIT_ENV, "50"))
        recorder = install_on_federate(
            federate,
            output_dir=output_dir,
            limit=limit,
            start_after_init=start_after_init,
        )
        federate._run()
    except Exception:
        logging.exception("Error occurred while running federate")
    finally:
        if recorder is not None:
            recorder.disable()
            recorder.write()
        resign()


def install_multiprocess_cprofile(
    output_dir: str = "tests/perf",
    start_after_init: bool = True,
    limit: int = 50,
) -> None:
    os.environ[CPROFILE_DIR_ENV] = output_dir
    os.environ[CPROFILE_START_AFTER_INIT_ENV] = "1" if start_after_init else "0"
    os.environ[CPROFILE_LIMIT_ENV] = str(limit)
    import hla.federate as hla_federate

    hla_federate._federate_worker = profiled_federate_worker


def summarize_wait_times(profile_dir: str = "tests/perf") -> None:
    fieldnames = [
        "federate",
        "total_s",
        "wait_s",
        "wait_pct",
        "active_s",
        "evoke_calls",
        "next_message_request_s",
        "next_message_request_calls",
        "time_advance_request_s",
        "time_advance_request_calls",
    ]
    rows = []
    for path in sorted(Path(profile_dir).glob("*.prof")):
        stats = pstats.Stats(str(path))
        total_s = stats.total_tt
        wait_s = 0.0
        evoke_calls = 0
        next_message_request_s = 0.0
        next_message_request_calls = 0
        time_advance_request_s = 0.0
        time_advance_request_calls = 0

        for (_, _, function), stat in stats.stats.items():
            _, total_calls, tottime, _, _ = stat
            if function == "<method 'evokeCallback' of 'rti1516e.RTIambassador' objects>":
                wait_s += tottime
                evoke_calls += total_calls
            elif function == "<method 'nextMessageRequest' of 'rti1516e.RTIambassador' objects>":
                next_message_request_s += tottime
                next_message_request_calls += total_calls
            elif function == "<method 'timeAdvanceRequest' of 'rti1516e.RTIambassador' objects>":
                time_advance_request_s += tottime
                time_advance_request_calls += total_calls

        rows.append({
            "federate": path.stem,
            "total_s": total_s,
            "wait_s": wait_s,
            "wait_pct": (wait_s / total_s * 100.0) if total_s else 0.0,
            "active_s": total_s - wait_s,
            "evoke_calls": evoke_calls,
            "next_message_request_s": next_message_request_s,
            "next_message_request_calls": next_message_request_calls,
            "time_advance_request_s": time_advance_request_s,
            "time_advance_request_calls": time_advance_request_calls,
        })

    rows.sort(key=lambda row: row["wait_s"])
    output_path = Path(profile_dir) / "wait_summary.csv"
    with output_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                **row,
                "total_s": f"{row['total_s']:.6f}",
                "wait_s": f"{row['wait_s']:.6f}",
                "wait_pct": f"{row['wait_pct']:.3f}",
                "active_s": f"{row['active_s']:.6f}",
                "next_message_request_s": f"{row['next_message_request_s']:.6f}",
                "time_advance_request_s": f"{row['time_advance_request_s']:.6f}",
            })

    print("\nFederate wait-time summary")
    print("| Federate | total_s | wait_s | wait% | active_s | evoke_calls |")
    print("|---|---:|---:|---:|---:|---:|")
    for row in rows:
        print(
            f"| {row['federate']} | {row['total_s']:.3f} | "
            f"{row['wait_s']:.3f} | {row['wait_pct']:.1f}% | "
            f"{row['active_s']:.3f} | {row['evoke_calls']} |"
        )
    print(f"Saved wait summary: {output_path}")


def summarize_cprofile_dir(profile_dir: str = "tests/perf", limit: int = 50) -> None:
    rows = []
    for path in Path(profile_dir).glob("*.cprofile.csv"):
        federate = path.name.removesuffix(".cprofile.csv")
        with path.open(newline="") as file:
            for row in csv.DictReader(file):
                rows.append((
                    float(row["tottime"]),
                    federate,
                    row["function"],
                    row["file"],
                    row["line"],
                    int(float(row["ncalls"])),
                    int(float(row["primitive_calls"])),
                    float(row["cumtime"]),
                ))
    rows.sort(key=lambda row: row[0], reverse=True)
    print("federate,function,file,line,ncalls,primitive_calls,tottime,cumtime")
    for tottime, federate, function, filename, line, total_calls, primitive_calls, cumtime in rows[:limit]:
        print(
            f"{federate},{function},{filename},{line},"
            f"{total_calls},{primitive_calls},{tottime:.6f},{cumtime:.6f}"
        )


if __name__ == "__main__":
    import sys

    profile_dir = sys.argv[1] if len(sys.argv) > 1 else "tests/perf"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    summarize_cprofile_dir(profile_dir, limit=limit)
