import json
import logging
import socket
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from scapy.all import Packet, Raw, hexdump
from scapy.fields import ByteEnumField, IntField, ShortEnumField, ShortField, SignedIntField

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sim_env.common import CastType, ModulationType, ProtocolType
from sim_env.messages import HeartbeatMessage, MessageType


logging.basicConfig(
    level=logging.INFO,
    format="[%(threadName)s] %(message)s",
)

PROTOCOL_TYPES = {int(protocol_type): protocol_type.name for protocol_type in ProtocolType}
CAST_TYPES = {int(cast_type): cast_type.name for cast_type in CastType}
MODULATION_TYPES = {int(modulation_type): modulation_type.name for modulation_type in ModulationType}
MESSAGE_TYPES = {int(message_type): message_type.name for message_type in MessageType}


class SimEnvRadioFrame(Packet):
    name = "SimEnvRadioFrame"
    fields_desc = [
        ByteEnumField("protocol_type", int(ProtocolType.Link16), PROTOCOL_TYPES),
        ByteEnumField("cast_type", int(CastType.Broadcast), CAST_TYPES),
        ShortEnumField("modulation_type", int(ModulationType.QPSK), MODULATION_TYPES),
        ByteEnumField("message_type", int(MessageType.Heartbeat), MESSAGE_TYPES),
        IntField("from_uid", 0),
        SignedIntField("to_uid", -1),
        IntField("freq_min", 0),
        IntField("freq_max", 0),
        ShortField("payload_len", 0),
    ]


@dataclass(frozen=True)
class DemoTransmitRequest:
    from_uid: int
    to_uid: int
    protocol_type: ProtocolType
    cast_type: CastType
    modulation_type: ModulationType
    message_type: MessageType
    freq_min: int
    freq_max: int
    payload: bytes


def build_request() -> DemoTransmitRequest:
    message = HeartbeatMessage(
        from_uid=1001,
        lon=120.1234,
        lat=30.5678,
        alt=9000.0,
    )
    semantic_payload = json.dumps(
        message.model_dump(mode="json"),
        separators=(",", ":"),
    ).encode()
    frame = (
        SimEnvRadioFrame(
            protocol_type=int(ProtocolType.Link16),
            cast_type=int(CastType.Broadcast),
            modulation_type=int(ModulationType.QPSK),
            message_type=int(MessageType.Heartbeat),
            from_uid=message.from_uid,
            to_uid=-1,
            freq_min=960_000_000,
            freq_max=963_000_000,
            payload_len=len(semantic_payload),
        )
        / Raw(semantic_payload)
    )
    return DemoTransmitRequest(
        from_uid=message.from_uid,
        to_uid=-1,
        protocol_type=ProtocolType.Link16,
        cast_type=CastType.Broadcast,
        modulation_type=ModulationType.QPSK,
        message_type=MessageType.Heartbeat,
        freq_min=960_000_000,
        freq_max=963_000_000,
        payload=bytes(frame),
    )


def dump_frame(title: str, frame: Packet) -> None:
    logging.info("%s", title)
    logging.info("summary: %s", frame.summary())
    logging.info("fields:\n%s", frame.show(dump=True))
    logging.info("hex:\n%s", hexdump(bytes(frame), dump=True))


def receiver(host: str, port: int, ready: threading.Event) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((host, port))
        sock.settimeout(5.0)
        ready.set()

        data, address = sock.recvfrom(65535)
        logging.info("收到 UDP datagram: from=%s len=%d", address, len(data))

    frame = SimEnvRadioFrame(data)
    dump_frame("解析 UDP payload 为 Scapy radio frame", frame)

    payload = bytes(frame[Raw].load) if Raw in frame else b""
    if len(payload) != frame.payload_len:
        raise ValueError(f"payload_len mismatch: field={frame.payload_len}, actual={len(payload)}")

    message = HeartbeatMessage.from_payload(
        ProtocolType(frame.protocol_type),
        MESSAGE_TYPES.get(frame.message_type, ""),
        json.loads(payload.decode()),
    )
    logging.info("还原语义消息: %s", message)


def sender(host: str, port: int, ready: threading.Event) -> None:
    ready.wait()
    request = build_request()
    logging.info("构造 DemoTransmitRequest: %s", request)

    frame = SimEnvRadioFrame(request.payload)
    dump_frame("TransmitRequest.payload 中保存的 Scapy radio frame bytes", frame)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(request.payload, (host, port))
        logging.info("已通过 UDP socket 发出 bytes: len=%d", len(request.payload))


def main(host: str = "127.0.0.1", port: int = 15116) -> None:
    ready = threading.Event()
    rx_thread = threading.Thread(
        target=receiver,
        args=(host, port, ready),
        name="RealDevice",
    )
    tx_thread = threading.Thread(
        target=sender,
        args=(host, port, ready),
        name="SimEnvUnit",
    )
    rx_thread.start()
    tx_thread.start()
    tx_thread.join()
    rx_thread.join()


if __name__ == "__main__":
    main()
