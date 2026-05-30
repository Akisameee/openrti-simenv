from collections import deque
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Set

from ..interactions import RadioSignal

if TYPE_CHECKING:
    from ..units import BaseUnit


class TopologyRouter:
    def __init__(self, unit: "BaseUnit") -> None:
        self.unit = unit

    @property
    def topology(self) -> Dict[int, List[int]]:
        return {
            from_uid: [link.to_uid for link in links]
            for from_uid, links in self.unit.topology_manager.topology_message.topology.items()
        }

    def get_next_hop(self, to_uid: int) -> Optional[int]:
        if to_uid == self.unit.data.uid:
            return self.unit.data.uid

        visited: Set[int] = {self.unit.data.uid}
        queue: deque[tuple[int, int]] = deque(
            (neighbor_uid, neighbor_uid)
            for neighbor_uid in self.topology.get(self.unit.data.uid, ())
        )
        while queue:
            uid, first_hop = queue.popleft()
            if uid in visited:
                continue
            if uid == to_uid:
                return first_hop
            visited.add(uid)
            for neighbor_uid in self.topology.get(uid, ()):
                if neighbor_uid not in visited:
                    queue.append((neighbor_uid, first_hop))
        return None

    def get_txid(self, to_uid: int) -> Optional[int]:
        next_hop = self.get_next_hop(to_uid)
        if next_hop is None or next_hop == self.unit.data.uid:
            return None
        radio_ids = self.unit.radio_map.get((self.unit.data.uid, next_hop))
        if radio_ids is None:
            return None
        txid, _ = radio_ids
        return txid

    def iter_txids(self, to_uids: Iterable[int]) -> Iterable[int]:
        seen: Set[int] = set()
        for to_uid in to_uids:
            txid = self.get_txid(to_uid)
            if txid is None or txid in seen:
                continue
            seen.add(txid)
            yield txid
        
    def send_on_txid(
        self,
        txid: int,
        payload: bytes,
        start_time: float,
    ) -> None:
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        self.unit.federate.send(
            transmitter.get_signal(payload, start_time),
            target_time=start_time
        )

    def send_to_uids(
        self,
        to_uids: Iterable[int],
        payload: bytes,
        start_time: float,
    ) -> None:
        for txid in self.iter_txids(to_uids):
            self.send_on_txid(txid, payload, start_time)
