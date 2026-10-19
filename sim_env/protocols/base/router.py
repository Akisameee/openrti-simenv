from collections import deque
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Set

if TYPE_CHECKING:
    from .topology import TopologyManager


class TopologyRouter:
    def __init__(self, network: "TopologyManager") -> None:
        self.network = network

    @property
    def topology(self) -> Dict[int, List[int]]:
        return {
            from_uid: [link.to_uid for link in links]
            for from_uid, links in self.network.topology_message.topology.items()
        }

    def get_next_hop(self, to_uid: int) -> Optional[int]:
        if to_uid == self.network.unit.data.uid:
            return self.network.unit.data.uid

        visited: Set[int] = {self.network.unit.data.uid}
        queue: deque[tuple[int, int]] = deque(
            (neighbor_uid, neighbor_uid)
            for neighbor_uid in self.topology.get(self.network.unit.data.uid, ())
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
        if next_hop is None or next_hop == self.network.unit.data.uid:
            return None
        radio_ids = self.network.radio_map.get((self.network.unit.data.uid, next_hop))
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
