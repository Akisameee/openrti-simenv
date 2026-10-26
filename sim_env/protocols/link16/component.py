import logging
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Callable

from ...common import ProtocolType
from ...messages import HeartbeatMessage, Message, MessageType
from ...runtime.scheduler import EventHandle
from ..common import ProtocolComponent, ProtocolContext, ReceivedFrame, ScheduledFrame
from ..packet import FastPacket
from .codec import Link16Codec
from .messages import J00InitialEntry, J22AirPPLI, J22ExtensionWord0
from .schedule import Link16Schedule


logger = logging.getLogger(__name__)
_LATITUDE_BITS = J22ExtensionWord0.wire_fields['latitude_code'].bits
_LONGITUDE_BITS = J22ExtensionWord0.wire_fields['longitude_code'].bits
_ALTITUDE_BITS = J22ExtensionWord0.wire_fields['altitude_code'].bits
_ALTITUDE_BIAS = 1000


class Link16State(Enum):
    STOPPED = 'stopped'
    WAITING_ENTRY = 'waiting_entry'
    ACTIVE = 'active'


@dataclass(frozen=True, slots=True)
class Link16Participant:
    lat: float
    lon: float
    alt: float
    source_track_number: int
    last_received: float


def _encode_angle(value: float, limit: float, width: int) -> int:
    if not isfinite(value) or not -limit <= value <= limit:
        raise ValueError(f'angle must be finite and within [-{limit}, {limit}] degrees')
    return round((value + limit) / (2 * limit) * ((1 << width) - 2))


def _decode_angle(code: int, limit: float, width: int) -> float | None:
    if code == (1 << width) - 1:
        return None
    return code / ((1 << width) - 2) * (2 * limit) - limit


class Link16ProtocolComponent(ProtocolComponent):
    """预配置网络入网、周期 J2.2 和本地参与者记录；初始时钟同步。"""

    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        if protocol_type != ProtocolType.Link16:
            raise ValueError("Link16ProtocolComponent requires ProtocolType.Link16")
        super().__init__(protocol_type, context, initial_state=Link16State.STOPPED)
        self.network_config = context.unit.team_config.link16
        if self.network_config is None:
            raise ValueError('Link16 requires link16 network configuration')
        index = self.network_config.radio_index
        unit = context.unit
        if index >= len(unit.data.txids) or index >= len(unit.data.rxids):
            raise ValueError(f'Link16 radio_index {index} requires a declared TX/RX pair')
        if not 0 <= context.owner < 1 << 15:
            raise ValueError('Link16 owner must fit the 15-bit station number')
        self.networking_txid = unit.data.txids[index]
        self.networking_rxid = unit.data.rxids[index]
        resources = [resource for resource in self.network_config.resources
                     if resource.tx_uid == context.owner]
        self.tx_resources = {resource.npg: resource for resource in resources}
        if len(self.tx_resources) != len(resources):
            raise ValueError('Link16 component currently requires a single resource per transmit NPG')
        ppli = [resource for npg, resource in self.tx_resources.items() if npg in (5, 6)]
        if len(ppli) != 1:
            raise ValueError(f'Link16 owner {context.owner} requires one PPLI transmit resource')
        self._ppli_resource = ppli[0]
        if self.network_config.participant_timeout <= self._ppli_resource.period:
            raise ValueError('participant_timeout must exceed the local PPLI resource period')
        self._schedule = Link16Schedule(context.clock, time_origin=self.network_config.time_origin)
        self.participants: dict[int, Link16Participant] = {}
        self._events: list[EventHandle] = []
        self._ignored_message_types: set[MessageType] = set()

    def validate(self) -> None:
        if self.networking_txid not in self.txids or self.networking_rxid not in self.rxids:
            raise ValueError('Link16 networking radio pair must use Link16')

    def start(self) -> None:
        if self.state is not Link16State.STOPPED or not self.context.unit.alive:
            return
        self.validate()
        if self.context.owner == self.network_config.ntr_uid:
            self._set_state(Link16State.ACTIVE)
            self._events.append(self.context.call_every(
                self.tx_resources[1].period, self._publish_entry,
                start_time=self.context.time, priority=-1,
            ))
        else:
            self._set_state(Link16State.WAITING_ENTRY)

    def reset(self) -> None:
        self._set_state(Link16State.STOPPED)

    def _on_state_changed(self, old_state: Enum, new_state: Enum) -> None:
        if new_state is Link16State.STOPPED:
            for handle in self._events:
                self.context.cancel(handle)
            self._events.clear()
            self.participants.clear()
        elif new_state is Link16State.ACTIVE:
            self._events.append(self.context.call_every(
                self._ppli_resource.period, self._publish_ppli,
                start_time=self.context.time,
            ))

    def _publish_entry(self) -> None:
        if not self.context.unit.alive:
            self.reset()
            return
        if self.state is not Link16State.ACTIVE or self.context.owner != self.network_config.ntr_uid:
            return
        self._schedule_payload(
            J00InitialEntry, self._encode_initial_entry, self.networking_txid,
            self.context.time + self.context.lookahead,
        )
        logger.info('[link16] ENTRY_TX owner=%d time=%.9f',
                    self.context.owner, self.context.time)

    def _encode_initial_entry(self, start_time: float) -> bytes:
        # 编码器在最终预约时刻调用；所有声明均进入实际 payload。
        ticks = round(self.context.clock.to_local(start_time) * (1 << 32))
        seconds, fraction = divmod(ticks, 1 << 32)
        local_time = self.context.clock.to_local(start_time) - self.network_config.time_origin
        day_slot = round(local_time * 128) % (86400 * 128)
        return Link16Codec.encode_message(J00InitialEntry,
            header={'source_track_number': self.context.owner}, message={
                'initial': {
                    'time_slot_number': day_slot % 98304,
                    'epoch_number': day_slot // 98304,
                },
                'extension': {
                    'network_time_seconds': seconds,
                    'network_time_fraction': fraction,
                    'time_quality': 15,
                },
            })

    def _publish_ppli(self) -> None:
        unit = self.context.unit
        if not unit.alive:
            self.reset()
            return
        if self.state is not Link16State.ACTIVE:
            return
        now = self.context.clock.time
        expired = [station for station, record in self.participants.items()
                   if now - record.last_received >= self.network_config.participant_timeout]
        for station in expired:
            del self.participants[station]
            logger.info('[link16] EXPIRE owner=%d track=%d', self.context.owner, station)
        pose = unit.data.pose
        self.schedule_message(HeartbeatMessage(
            from_uid=self.context.owner, lat=pose.lat, lon=pose.lon, alt=pose.alt,
        ), self.networking_txid, self.context.time + self.context.lookahead)
        logger.debug('[link16] PPLI_TX owner=%d participants=%d',
                     self.context.owner, len(self.participants))

    def validate_send(self, message: Message, txid: int) -> None:
        super().validate_send(message, txid)
        if message.message_type in self._message_encoders:
            if self.state is not Link16State.ACTIVE:
                raise RuntimeError(f'Link16 business traffic requires ACTIVE, current state is {self.state}')
            if txid != self.networking_txid:
                raise ValueError(f'Link16 transmitter {txid} has no configured network resources')

    def schedule_message(
        self, message: Message, txid: int, start_time: float, slot_end_time: float | None = None,
    ) -> None:
        self.validate_send(message, txid)
        if slot_end_time is not None:
            raise ValueError('Link16 slot_end_time is determined by its network resources')
        payload = self.encode(message)
        if payload is not None:
            self._schedule_payload(self._message_encoders[message.message_type][1],
                                   payload, txid, start_time)

    def _schedule_payload(
        self, message_type: type[FastPacket], payload: bytes | Callable[[float], bytes],
        txid: int, start_time: float,
    ) -> None:
        self.validate()
        if txid != self.networking_txid:
            raise ValueError(f'Link16 transmitter {txid} has no configured network resources')
        if self.state is not Link16State.ACTIVE:
            raise RuntimeError(f'Link16 transmission requires ACTIVE, current state is {self.state}')
        if not isfinite(start_time):
            raise ValueError('Link16 start_time must be finite')
        resources = [self.tx_resources[npg] for npg in self._message_npgs.get(message_type, ())
                     if npg in self.tx_resources]
        if len(resources) != 1:
            raise ValueError(f'Link16 owner {self.context.owner} has no unique resource for {message_type.__name__}')
        resource = resources[0]
        size = Link16Codec.frame_size(message_type)
        word_count = Link16Codec.word_count(message_type)
        slot, start, end = self._schedule.find_slot(
            resource, max(start_time, self.context.time + self.context.lookahead),
            self.context.time, word_count=word_count,
        )
        encoded = payload(start) if callable(payload) else payload
        if len(encoded) != size:
            raise ValueError('Link16 frame length must match its registered message')
        self.context.schedule_frame(ScheduledFrame(
            start_time=start, txid=txid, payload=encoded, slot_end_time=end,
        ))
        self._schedule.reserve(start, end)
        logger.debug(
            '[link16] RESERVE owner=%d message=%s npg=%d net=%d block=%s-%d-%d '
            'slot=%d epoch=%d now=%.9f local=%.9f start=%.9f end=%.9f words=%d/%d bytes=%d',
            self.context.owner, message_type.__name__, resource.npg, resource.net,
            resource.slot_set, resource.index, resource.rrn, slot % 98304, slot // 98304,
            self.context.time, self.context.clock.time, start, end,
            word_count, resource.word_capacity, len(encoded),
        )

    def receive(self, frame: ReceivedFrame) -> None:
        if frame.receive_rxid not in self.rxids:
            raise ValueError(f'receiver {frame.receive_rxid} is not assigned to Link16')
        if self.state is Link16State.STOPPED or frame.receive_rxid != self.networking_rxid:
            return
        try:
            message_type, fields = Link16Codec.decode_message(frame.payload)
        except ValueError as exc:
            logger.warning('[link16] owner=%d dropping invalid frame: %s', self.context.owner, exc)
            return
        source = fields['header']['source_track_number']
        if message_type is J00InitialEntry:
            self._receive_entry(source, fields['message'])
            return
        if self.state is not Link16State.ACTIVE:
            return
        decoder = self._message_decoders.get(message_type)
        if decoder is None:
            logger.debug('[link16] owner=%d ignoring control message %s',
                         self.context.owner, message_type.__name__)
            return
        message = decoder(self, fields['message'])
        if message is None:
            return
        if isinstance(message, HeartbeatMessage):
            if message.from_uid != self.context.owner:
                self.participants[message.from_uid] = Link16Participant(
                    lat=message.lat, lon=message.lon, alt=message.alt,
                    source_track_number=source,
                    last_received=self.context.clock.to_local(frame.receive_time),
                )
                logger.debug('[link16] PPLI_RX owner=%d track=%d source=%d participants=%d',
                             self.context.owner, message.from_uid, source, len(self.participants))
            return
        self.context.deliver_message(message, frame)

    def _receive_entry(self, source: int, fields: dict) -> None:
        if self.state is not Link16State.WAITING_ENTRY or source != self.network_config.ntr_uid:
            return
        if (fields['extension']['time_quality'] != 15
                or fields['initial']['time_slot_number'] >= 98304
                or fields['initial']['epoch_number'] >= 113):
            return
        # 本轮假定初始时钟同步；这里只完成入网准入，不根据交付时间校时。
        self._set_state(Link16State.ACTIVE)
        logger.info('[link16] ENTRY_RX owner=%d ntr=%d time=%.9f',
                    self.context.owner, source, self.context.time)

    def encode(self, message: Message) -> bytes | None:
        encoder = self._message_encoders.get(message.message_type)
        if encoder is None or not isinstance(message, encoder[0]):
            if message.message_type not in self._ignored_message_types:
                logger.error(
                    '[link16] owner=%d unsupported message type %s; ignoring messages of this type',
                    self.context.owner, message.message_type.name,
                )
                self._ignored_message_types.add(message.message_type)
            return None
        # 当前场景约定 UID 直接作为 15 位站号，越界由 Codec 拒绝，不截位。
        return Link16Codec.encode_message(
            encoder[1], header={'source_track_number': self.context.owner},
            message=encoder[2](self, message),
        )

    def decode(self, payload: bytes) -> Message | None:
        message_type, fields = Link16Codec.decode_message(payload)
        decoder = self._message_decoders.get(message_type)
        if decoder is None:
            raise ValueError(f'no business decoder registered for {message_type.__name__}')
        return decoder(self, fields['message'])

    def _encode_air_ppli(self, message: HeartbeatMessage) -> dict:
        maximum = (1 << _ALTITUDE_BITS) - 2 - _ALTITUDE_BIAS
        if not isfinite(message.alt) or not -_ALTITUDE_BIAS <= message.alt <= maximum:
            raise ValueError(f'altitude must be finite and within [-{_ALTITUDE_BIAS}, {maximum}] metres')
        return {
            'initial': {'track_number': message.from_uid},
            'extension': {
                'latitude_code': _encode_angle(message.lat, 90, _LATITUDE_BITS),
                'longitude_code': _encode_angle(message.lon, 180, _LONGITUDE_BITS),
                'altitude_code': round(message.alt) + _ALTITUDE_BIAS,
            },
        }

    def _decode_air_ppli(self, fields: dict) -> HeartbeatMessage | None:
        track_number = fields['initial']['track_number']
        extension = fields['extension']
        lat = _decode_angle(extension['latitude_code'], 90, _LATITUDE_BITS)
        lon = _decode_angle(extension['longitude_code'], 180, _LONGITUDE_BITS)
        altitude = extension['altitude_code']
        alt = None if altitude == (1 << _ALTITUDE_BITS) - 1 else float(altitude - _ALTITUDE_BIAS)
        if lat is None or lon is None or alt is None:
            logger.warning(
                '[link16] owner=%d ignoring J2.2 with incomplete position: track=%d',
                self.context.owner, track_number,
            )
            return None
        return HeartbeatMessage(from_uid=track_number, lat=lat, lon=lon, alt=alt)

    _message_encoders = {
        MessageType.Heartbeat: (HeartbeatMessage, J22AirPPLI, _encode_air_ppli),
    }
    _message_decoders = {
        J22AirPPLI: _decode_air_ppli,
    }
    _message_npgs = {
        J00InitialEntry: (1,),
        J22AirPPLI: (5, 6),
    }
