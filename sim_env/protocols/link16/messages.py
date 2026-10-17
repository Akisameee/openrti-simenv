"""从 format.xml 生成的 Link16 报文结构。"""

from pathlib import Path

from ..xml_loader import load_packet_definitions


formats = load_packet_definitions(Path(__file__).with_name('format.xml'), module=__name__)
globals().update(formats.enums)
globals().update(formats.packets)

__all__ = [*formats.enums, *formats.packets]
