"""读取 FOM 类型上的 wire 位布局并生成固定 FastPacket 类。"""

from dataclasses import dataclass, replace
from enum import IntEnum
from pathlib import Path
import xml.etree.ElementTree as ET

from scapy.fields import BitEnumField, BitField, PacketField

from .packet import FastPacket


FOM_NAMESPACE = 'http://standards.ieee.org/IEEE1516-2010'
WIRE_NAMESPACE = 'urn:openrti-simenv:wire'
_NS = {'f': FOM_NAMESPACE, 'w': WIRE_NAMESPACE}
_RESERVED_FIELD_NAMES = set(dir(FastPacket)) | {
    'wire_size', 'wire_fields', 'wire_bit_numbering', 'wire_message',
}


@dataclass(frozen=True, slots=True)
class WireField:
    name: str
    offset: int
    bits: int
    default: int = 0
    fixed: bool = False
    enum: str | None = None
    packet_type: str | None = None
    description: str = ''
    sources: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class PacketDefinitions:
    packets: dict[str, type[FastPacket]]
    enums: dict[str, type[IntEnum]]


def _attributes(node: ET.Element, allowed: set[str], required: set[str] = frozenset()) -> None:
    unknown = node.attrib.keys() - allowed
    missing = required - node.attrib.keys()
    if unknown or missing:
        raise ValueError(f'{node.tag}: unknown attributes {sorted(unknown)}, missing attributes {sorted(missing)}')


def _documentation(node: ET.Element) -> tuple[str, tuple[dict[str, str], ...]]:
    description, sources = '', []
    for child in node:
        if child.tag == f'{{{WIRE_NAMESPACE}}}description' and not description:
            _attributes(child, set())
            description = (child.text or '').strip()
        elif child.tag == f'{{{WIRE_NAMESPACE}}}source':
            _attributes(child, {'aspect', 'reference', 'confidence'}, {'aspect', 'reference', 'confidence'})
            sources.append({**child.attrib, 'description': (child.text or '').strip()})
        else:
            raise ValueError(f'unsupported wire documentation: {child.tag}')
    return description, tuple(sources)


def _field(node: ET.Element) -> WireField:
    _attributes(node, {'name', 'bitOffset', 'bitLength', 'default', 'fixed', 'enum', 'type'},
                {'name', 'bitOffset', 'bitLength'})
    name = node.attrib['name']
    if not name.isidentifier() or name.startswith('_') or name in _RESERVED_FIELD_NAMES:
        raise ValueError(f'invalid or reserved field name: {name!r}')
    if 'fixed' in node.attrib and 'default' in node.attrib:
        raise ValueError('a field cannot specify both fixed and default')
    if 'type' in node.attrib and {'fixed', 'default', 'enum'} & node.attrib.keys():
        raise ValueError('nested packet fields cannot specify scalar defaults or enums')
    description, sources = _documentation(node)
    field = WireField(
        node.attrib['name'], int(node.attrib['bitOffset']), int(node.attrib['bitLength']),
        int(node.get('fixed', node.get('default', '0'))), 'fixed' in node.attrib,
        node.get('enum'), node.get('type'), description, sources,
    )
    if field.offset < 0 or field.bits <= 0 or not 0 <= field.default < (1 << field.bits):
        raise ValueError(f'{field.name}: invalid offset, width or unsigned default')
    return field


def _check_fields(fields: list[WireField], start: int, bits: int) -> None:
    names = [field.name for field in fields]
    if not fields or len(set(names)) != len(names):
        raise ValueError('a layout requires fields with unique names')
    cursor = start
    for field in sorted(fields, key=lambda item: item.offset):
        if field.offset != cursor:
            raise ValueError(f'{field.name}: overlapping or uncovered bits at offset {cursor}')
        cursor += field.bits
    if cursor != start + bits:
        raise ValueError(f'fields cover bits {start}..{cursor}, expected {start}..{start + bits}')


def load_packet_definitions(path: Path, *, module: str) -> PacketDefinitions:
    """加载固定字节容器及其 wire 布局；不涉及 RTI 注册和业务消息转换。"""
    root = ET.parse(path).getroot()
    if root.tag != f'{{{FOM_NAMESPACE}}}objectModel':
        raise ValueError('packet definitions require an IEEE 1516-2010 objectModel')
    data_types = root.find('f:dataTypes', _NS)
    if data_types is None:
        raise ValueError('packet definitions require dataTypes')

    def named_nodes(query):
        result = {}
        for node in data_types.findall(query, _NS):
            name = node.findtext('f:name', namespaces=_NS)
            if not name or not name.isidentifier() or name in result:
                raise ValueError(f'invalid or duplicate type name: {name!r}')
            result[name] = node
        return result

    arrays = named_nodes('f:arrayDataTypes/f:arrayData')
    records = named_nodes('f:fixedRecordDataTypes/f:fixedRecordData')
    enum_nodes = named_nodes('f:enumeratedDataTypes/f:enumeratedData')
    if len(set(arrays) | set(records) | set(enum_nodes)) != len(arrays) + len(records) + len(enum_nodes):
        raise ValueError('FOM data type names must be unique')
    enums = {}
    for name, node in enum_nodes.items():
        members = {}
        for member in node.findall('f:enumerator', _NS):
            key = member.findtext('f:name', namespaces=_NS)
            if not key or not key.isidentifier() or key in members:
                raise ValueError(f'{name}: invalid or duplicate enumerator {key!r}')
            members[key] = int(member.findtext('f:value', namespaces=_NS))
        if not members:
            raise ValueError(f'{name}: an enum requires members')
        enums[name] = IntEnum(name, members, module=module)

    layouts = {}
    for name, node in records.items():
        entries = node.findall('w:layout', _NS)
        if len(entries) > 1:
            raise ValueError(f'{name}: duplicate wire layouts')
        if entries:
            layouts[name] = entries[0]
    if not layouts:
        raise ValueError('no wire layouts were found')

    packets, building = {}, set()

    def build(name):
        if name in packets:
            return packets[name]
        if name in building:
            raise ValueError(f'{name}: cyclic packet references')
        if name not in layouts:
            raise ValueError(f'unknown packet type: {name}')
        building.add(name)
        try:
            node, layout = records[name], layouts[name]
            _attributes(layout, {'sizeBits', 'bitNumbering', 'extends', 'message', 'displayName'})
            container_fields = node.findall('f:field', _NS)
            if (node.findtext('f:encoding', namespaces=_NS) != 'HLAfixedRecord'
                    or len(container_fields) != 1
                    or container_fields[0].findtext('f:name', namespaces=_NS) != 'Data'):
                raise ValueError(f'{name}: expected an HLAfixedRecord with one Data field')
            array_name = container_fields[0].findtext('f:dataType', namespaces=_NS)
            array = arrays.get(array_name)
            if (array is None or array.findtext('f:dataType', namespaces=_NS) != 'HLAoctet'
                    or array.findtext('f:encoding', namespaces=_NS) != 'HLAfixedArray'):
                raise ValueError(f'{name}: Data requires a fixed HLAoctet array')
            size_bits = int(array.findtext('f:cardinality', namespaces=_NS)) * 8
            if size_bits <= 0 or int(layout.get('sizeBits', str(size_bits))) != size_bits:
                raise ValueError(f'{name}: wire size does not match the FOM byte container')
            parent = build(layout.attrib['extends']) if 'extends' in layout.attrib else FastPacket
            if parent is not FastPacket and parent.wire_size * 8 != size_bits:
                raise ValueError(f'{name}: a derived packet must preserve its base size')
            numbering = layout.get('bitNumbering', getattr(parent, 'wire_bit_numbering', None))
            if numbering not in ('lsb0', 'msb0'):
                raise ValueError(f'{name}: bitNumbering must be lsb0 or msb0')
            if parent is not FastPacket and numbering != parent.wire_bit_numbering:
                raise ValueError(f'{name}: a derived packet must preserve its base bit numbering')
            fields = list(getattr(parent, 'wire_fields', {}).values())
            touched = set()
            for operation in layout:
                if operation.tag == f'{{{WIRE_NAMESPACE}}}field':
                    field = _field(operation)
                    key = field.name
                    fields.append(field)
                elif operation.tag in (f'{{{WIRE_NAMESPACE}}}set', f'{{{WIRE_NAMESPACE}}}replace'):
                    key = operation.get('field')
                    index = next((i for i, field in enumerate(fields) if field.name == key), None)
                    if index is None:
                        raise ValueError(f'{name}: unknown inherited field {key!r}')
                    original = fields[index]
                    if operation.tag == f'{{{WIRE_NAMESPACE}}}set':
                        _attributes(operation, {'field', 'fixed', 'default'}, {'field'})
                        if original.packet_type or len({'fixed', 'default'} & operation.attrib.keys()) != 1:
                            raise ValueError(f'{name}.{key}: set requires one scalar fixed or default value')
                        description, sources = _documentation(operation)
                        value = int(operation.get('fixed', operation.get('default')))
                        if not 0 <= value < (1 << original.bits):
                            raise ValueError(f'{name}.{key}: value does not fit its width')
                        if original.fixed and value != original.default:
                            raise ValueError(f'{name}.{key}: inherited fixed values cannot be changed')
                        fields[index] = replace(original, default=value,
                                                fixed=original.fixed or 'fixed' in operation.attrib,
                                                description=description or original.description,
                                                sources=original.sources + sources)
                    else:
                        _attributes(operation, {'field'}, {'field'})
                        if original.packet_type or original.fixed:
                            raise ValueError(f'{name}.{key}: only variable scalar regions can be replaced')
                        if any(child.tag != f'{{{WIRE_NAMESPACE}}}field' for child in operation):
                            raise ValueError(f'{name}.{key}: replace accepts only wire:field')
                        replacements = [_field(child) for child in operation]
                        _check_fields(replacements, original.offset, original.bits)
                        fields[index:index + 1] = replacements
                else:
                    raise ValueError(f'{name}: unsupported wire operation {operation.tag}')
                if key in touched:
                    raise ValueError(f'{name}: repeated field operation {key!r}')
                touched.add(key)
            _check_fields(fields, 0, size_bits)
            if numbering == 'lsb0' and any(field.packet_type for field in fields):
                raise ValueError(f'{name}: nested packets require msb0 composition')
            fields.sort(key=lambda field: field.offset, reverse=numbering == 'lsb0')
            scapy_fields = []
            for index, field in enumerate(fields):
                if field.packet_type:
                    child = build(field.packet_type)
                    if field.offset % 8 or field.bits != child.wire_size * 8:
                        raise ValueError(f'{name}.{field.name}: nested packet size or alignment mismatch')
                    scapy_fields.append(PacketField(field.name, child(), child))
                else:
                    options = {}
                    if numbering == 'lsb0':
                        if index == 0:
                            options['tot_size'] = -(size_bits // 8)
                        if index == len(fields) - 1:
                            options['end_tot_size'] = -(size_bits // 8)
                    if field.enum:
                        if field.enum not in enums:
                            raise ValueError(f'{name}.{field.name}: unknown enum {field.enum!r}')
                        scapy_fields.append(BitEnumField(field.name, field.default, field.bits,
                                                         enums[field.enum], **options))
                    else:
                        scapy_fields.append(BitField(field.name, field.default, field.bits, **options))
            message = layout.get('message', 'false')
            if message not in ('true', 'false', '1', '0'):
                raise ValueError(f'{name}: invalid message flag')
            packet_type = type(name, (parent,), {
                '__module__': module,
                '__doc__': node.findtext('f:semantics', default='', namespaces=_NS),
                'name': layout.get('displayName', name),
                'fields_desc': scapy_fields,
                'constant_fields': tuple(field.name for field in fields if field.fixed),
                'wire_size': size_bits // 8,
                'wire_fields': {field.name: field for field in fields},
                'wire_bit_numbering': numbering,
                'wire_message': message in ('true', '1'),
            })
            packet_type._layout()
            packet_type._default_values()
            packets[name] = packet_type
            return packet_type
        finally:
            building.remove(name)

    for name in layouts:
        build(name)
    return PacketDefinitions(packets, enums)
