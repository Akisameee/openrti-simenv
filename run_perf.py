import argparse
import logging
import time
from pathlib import Path

from hla import FOMRegistry
from sim_env.configs import SimulationConfig, get_env
from sim_env.monitor_federate import MonitorFederate
from tests.cprofile_profiler import install_multiprocess_cprofile, summarize_cprofile_dir


class PerfMonitorFederate(MonitorFederate):
    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        self.play()

        run_until = self.config.max_run_time
        while any(f.process.is_alive() for f in self.federates.values()) and self.time < run_until:
            self.evoke_all_callbacks()
            target_time = min(self.time + self.config.update_interval, run_until)
            self.time_advance(target_time)

        self.terminate()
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
    parser.add_argument("--env", default="offline_41_41", help="init env name")
    parser.add_argument("--time", type=float, default=50.0, help="simulation seconds to run")
    parser.add_argument("--perf-dir", default="tests/perf", help="profile output directory")
    parser.add_argument("--fom-path", default="./sim_env/simenv.xml", help="generated FOM path")
    parser.add_argument("--n-link-federate", type=int, default=None, help="override TransmitFederate count")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    profile_dir = Path(args.perf_dir)
    clear_profile_dir(profile_dir)
    install_multiprocess_cprofile(
        str(profile_dir),
        start_after_init=True,
        limit=50,
    )

    FOMRegistry.generate_xml(args.fom_path)
    config = SimulationConfig(**get_env(args.env))
    config.max_run_time = args.time
    if args.n_link_federate is not None:
        config.n_link_federate = args.n_link_federate

    monitor = PerfMonitorFederate(
        config=config,
        fom_path=args.fom_path,
    )
    monitor._run()
    summarize_cprofile_dir(str(profile_dir), limit=50)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="[%(processName)s] %(message)s",
    )
    main()
