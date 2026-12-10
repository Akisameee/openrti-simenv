import logging
import multiprocessing
import threading
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Optional

from simpy import Environment

from hla import HLAFederate

from ..interactions import TerminationEvent

if TYPE_CHECKING:
    from ..schemas import SimulationConfig


class SimulationFederate(HLAFederate):
    advance_mode: ClassVar[Literal["tar", "nmr"]] = "tar"

    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
        **kwargs: Any,
    ) -> None:
        self.fid = fid
        self.config = config
        logging.getLogger().setLevel(config.log_level)
        super().__init__(
            name=f"{config.federation_name}_{type(self).__name__}_{fid}",
            rtinode_address=config.rtinode_address,
        )
        self.barrier = barrier
        self.stop_event = stop_event
        self.terminated = False
        self.env = Environment()
        self.processes_started = False

    def _rti_register(self) -> None:
        raise NotImplementedError

    def start_processes(self) -> None:
        pass

    def after_time_management_enabled(self) -> None:
        pass

    def on_advance_requested(self, target_time: float) -> None:
        pass

    def on_advance_wait(self) -> bool:
        return False

    def on_time_advanced(self) -> None:
        logging.debug("已推进到 %.4fs", self.time)

    @property
    def idle_advance_interval(self) -> float:
        return self.config.update_interval

    def _on_termination(
        self,
        interaction: TerminationEvent,
        timestamp: Optional[float],
    ) -> None:
        self.terminated = True

    def initialize(self) -> None:
        self.connect()
        logging.info("已连接")
        self.handle = self.join_federation(self.config.federation_name)
        logging.info("已加入联邦: %s", self.config.federation_name)

        self._rti_register()
        self.register_interaction(TerminationEvent, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent, self._on_termination)
        if self.barrier:
            self.barrier.wait()

        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        self.after_time_management_enabled()
        logging.info("初始化完成")

    def _request_advance(self, target_time: float) -> None:
        if self.advance_mode == "nmr":
            self.next_message_advance(target_time, wait=False)
        else:
            self.time_advance(target_time, wait=False)

    def _next_rti_advance_time(self) -> float:
        return min(
            self.env.peek(),
            self.time + self.idle_advance_interval,
            self.config.max_run_time,
        )

    def _advance_env(self) -> None:
        target_time = self.time
        while True:
            if self.env.peek() <= target_time:
                self.env.step()
            elif self.env.now < target_time:
                self.env.run(until=target_time)
            else:
                return

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        self.processes_started = True
        self.start_processes()
        logging.info(
            "[scheduler] START mode=%s time=%.9f lookahead=%.9f end=%.9f",
            self.advance_mode, self.time, self.lookahead, self.config.max_run_time,
        )

        while not self.terminated and not self.should_stop:
            self.evoke_all_callbacks()
            self._advance_env()
            target_time = self._next_rti_advance_time()
            if self.time >= self.config.max_run_time:
                logging.info(
                    "[scheduler] STOP time=%.9f next=%.9f end=%.9f",
                    self.time, target_time, self.config.max_run_time,
                )
                break
            if target_time <= self.time:
                raise RuntimeError(f"scheduler did not advance logical time: {target_time}")

            logging.debug(
                "[scheduler] REQUEST mode=%s current=%.9f target=%.9f next_event=%s",
                self.advance_mode, self.time, target_time, self.env.peek(),
            )
            self._request_advance(target_time)
            self.on_advance_requested(target_time)
            while not self.time_granted and not self.should_stop and not self.terminated:
                worked = self.on_advance_wait()
                self.evoke_all_callbacks(0.0 if worked else 0.01)
            if self.should_stop or self.terminated:
                break
            logging.debug(
                "[scheduler] GRANT mode=%s requested=%.9f granted=%.9f early=%s",
                self.advance_mode, target_time, self.time, self.time < target_time,
            )
            self._advance_env()
            self.on_time_advanced()

    @classmethod
    def run(
        cls,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
    ) -> multiprocessing.Process:
        return super().run(
            fid=fid,
            config=config,
            barrier=barrier,
            stop_event=stop_event,
            name=f"{config.federation_name}_{cls.__name__}_{fid}",
        )
