import argparse
import logging
import time
from pathlib import Path

from hla import FOMRegistry
from sim_env.schemas import PlayRequest, SimulationConfig, TerminateRequest
from sim_env.monitor_federate import MonitorFederate
from tests.cprofile_profiler import (
    install_multiprocess_cprofile,
    summarize_cprofile_dir,
    summarize_wait_times,
)


class PerfMonitorFederate(MonitorFederate):
    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        self.play(PlayRequest())
        start_time = self.time
        started_at = time.perf_counter()

        run_until = self.config.max_run_time
        while any(f.process.is_alive() for f in self.federates.values()) and self.time < run_until:
            self.evoke_all_callbacks()
            target_time = min(self.time + self.config.update_interval, run_until)
            self.time_advance(target_time)

        elapsed = time.perf_counter() - started_at
        simulated = self.time - start_time
        logging.info(
            "[perf] simulated=%.6fs wall=%.6fs speed=%.3fx target=%.6fs",
            simulated, elapsed, simulated / elapsed if elapsed > 0 else 0.0, run_until,
        )
        self.terminate(TerminateRequest())
        deadline = time.time() + 10.0
        while any(f.process.is_alive() for f in self.federates.values()) and time.time() < deadline:
            self.evoke_all_callbacks()
            time.sleep(0.01)

        for federate in self.federates.values():
            federate.process.join(timeout=0.1)
            if federate.process.is_alive():
                federate.process.terminate()


def clear_profile_dir(profile_dir: Path) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    for pattern in ("*.csv", "*.prof"):
        for path in profile_dir.glob(pattern):
            path.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run headless SimEnv performance profiling.")
    scene = parser.add_mutually_exclusive_group()
    scene.add_argument("--env", default="offline_41_41", help="init env name")
    scene.add_argument("--config", type=Path, help="init env JSON path (overrides --env default)")
    parser.add_argument("--log-level", type=int, choices=(10, 20, 30, 40, 50),
                        help="override scene log level; use 20 to exclude DEBUG logging")
    parser.add_argument("--time", type=float, default=50.0, help="simulation seconds to run")
    parser.add_argument("--perf-dir", default="tests/perf", help="profile output directory")
    parser.add_argument("--fom-path", default="./sim_env/simenv.xml", help="generated FOM path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config_path = args.config if args.config is not None else Path(f"resources/init_envs/{args.env}.json")
    config = SimulationConfig.from_env_file(config_path)
    config.max_run_time = args.time
    config.fom_path = args.fom_path
    if args.log_level is not None:
        config.log_level = args.log_level
    logging.getLogger().setLevel(config.log_level)
    logging.info("加载性能场景: %s", config_path)
    profile_dir = Path(args.perf_dir)
    clear_profile_dir(profile_dir)
    install_multiprocess_cprofile(
        str(profile_dir),
        start_after_init=True,
        limit=50,
    )

    FOMRegistry.generate_xml(args.fom_path)
    monitor = PerfMonitorFederate(
        config=config,
        fom_path=args.fom_path,
    )
    monitor._run()
    summarize_wait_times(str(profile_dir))
    summarize_cprofile_dir(str(profile_dir), limit=50)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="[%(processName)s] %(message)s",
    )
    main()
