import json

from scapy.all import Ether, IP, UDP, Raw, Packet, bind_layers, hexdump
from scapy.fields import ByteEnumField, IntField, ShortField


MESSAGE_TYPES = {
    0: "HEARTBEAT",
    1: "ALLEY_POSITION",
    2: "ENEMY_POSITION",
    3: "TASK",
    4: "TOPOLOGY",
}

PROTOCOL_TYPES = {
    0: "BASE",
    1: "UNKNOWN",
    2: "LINK11",
    3: "LINK16",
    4: "CONVERTER",
}


class SimEnvHeader(Packet):
    name = "SimEnvHeader"
    fields_desc = [
        ByteEnumField("protocol_type", 3, PROTOCOL_TYPES),
        ByteEnumField("message_type", 4, MESSAGE_TYPES),
        IntField("from_uid", 1001),
        IntField("to_uid", 1002),
        ShortField("payload_len", 0),
    ]


bind_layers(UDP, SimEnvHeader, dport=15116)


def dump_bytes(label: str, data: bytes) -> None:
    print(f"\n=== {label} ===")
    print(f"type: {type(data)!r}")
    print(f"len: {len(data)}")
    print(f"bytes: {data!r}")
    print("hex:")
    print(hexdump(data, dump=True))


def dump_packet(label: str, packet: Packet) -> None:
    data = bytes(packet)
    print(f"\n=== {label} ===")
    print(f"type: {type(packet)!r}")
    print(f"summary: {packet.summary()}")
    print(f"len(bytes(packet)): {len(data)}")
    print("fields/layers:")
    print(packet.show(dump=True))
    print("hex:")
    print(hexdump(data, dump=True))


def main() -> None:
    semantic_message = {
        "topology": {
            "1001": [
                {
                    "to_uid": 1002,
                    "freq_band": {
                        "freq_min": 960_000_000,
                        "freq_max": 963_000_000,
                    },
                }
            ]
        }
    }
    semantic_payload = json.dumps(semantic_message, separators=(",", ":")).encode()
    dump_bytes("semantic payload bytes, current sim_env payload content", semantic_payload)

    simenv_packet = (
        SimEnvHeader(
            protocol_type=3,
            message_type=4,
            from_uid=1001,
            to_uid=1002,
            payload_len=len(semantic_payload),
        )
        / Raw(semantic_payload)
    )
    dump_packet("custom protocol packet: SimEnvHeader / Raw(JSON)", simenv_packet)

    ip_packet = IP(src="10.0.0.1", dst="10.0.0.2") / UDP(sport=15116, dport=15116) / simenv_packet
    dump_packet("network packet: IP / UDP / SimEnvHeader / Raw(JSON)", ip_packet)

    ethernet_frame = (
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src="10.0.0.1", dst="10.0.0.2")
        / UDP(sport=15116, dport=15116)
        / simenv_packet
    )
    dump_packet("ethernet frame: Ether / IP / UDP / SimEnvHeader / Raw(JSON)", ethernet_frame)

    frame_bytes = bytes(ethernet_frame)
    parsed_frame = Ether(frame_bytes)
    dump_packet("parsed back from ethernet frame bytes", parsed_frame)

    parsed_payload = bytes(parsed_frame[Raw].load)
    dump_bytes("parsed Raw payload bytes", parsed_payload)
    print("\n=== parsed semantic message ===")
    print(json.loads(parsed_payload.decode()))


if __name__ == "__main__":
    main()
