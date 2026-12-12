import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET

from pydantic import ValidationError

from sim_env.common import ProtocolType, Team
from sim_env.protocols.olsrv2.config import OLSRv2Config
from sim_env.schemas.config import SimulationConfig, TeamConfig
from sim_env.radios import FrequencyBand
from sim_env.units import NetworkInterface, UnitData


def interface_config(**changes):
    return dict(name='radio', txid=10, rxid=20,
                addresses=['10.0.0.1', '10.0.0.2'], source_address='10.0.0.1',
                mac='02:00:00:00:00:01') | changes


def unit_data(**changes):
    return UnitData(**(dict(uid=1, team=Team.Red, pose=dict(lon=0, lat=0, alt=0),
        protocol_types=[ProtocolType.OLSRv2], txids=[10], rxids=[20],
        network_interfaces=[interface_config()]) | changes))


class OLSRv2ConfigTests(unittest.TestCase):
    def test_defaults_and_json_roundtrip(self):
        unit = unit_data()
        team = TeamConfig(olsrv2_config={})
        self.assertEqual(unit.network_interfaces[0].mtu, 1500)
        self.assertEqual(str(team.olsrv2_config.control_ip), '224.0.0.109')
        self.assertEqual(team.olsrv2_config.control_port, 269)
        self.assertEqual(team.olsrv2_config.hello_parameters.hello_interval, 2)
        self.assertEqual(team.olsrv2_config.tc_parameters.interval, 5)
        self.assertEqual(UnitData.model_validate_json(unit.model_dump_json()), unit)
        self.assertEqual(TeamConfig.model_validate_json(team.model_dump_json()), team)
        self.assertNotIn('olsrv2', UnitData.model_fields)
        self.assertNotIn('interfaces', OLSRv2Config.model_fields)

    def test_team_control_port(self):
        for port in (1, 270, 65535):
            with self.subTest(port=port):
                team = TeamConfig(olsrv2_config={'control_port': port})
                self.assertEqual(team.olsrv2_config.control_port, port)
        for port in (0, 65536, True, '269'):
            with self.subTest(port=port), self.assertRaises(ValidationError):
                OLSRv2Config(control_port=port)

    def test_interface_hla_roundtrip_and_empty_array(self):
        unit = unit_data()
        record = unit.network_interfaces[0]
        decoded = NetworkInterface.decode(NetworkInterface.encode(record))
        self.assertEqual(decoded, record)
        array = UnitData.__hla_attr_metas__['network_interfaces'].data_type
        self.assertEqual(array.decode(array.encode([record])), [record])
        self.assertEqual(array.decode(array.encode([])), [])
        target = [decoded]
        self.assertEqual(array.decode(array.encode([]), target), [])

    def test_fom_matches_interface_record(self):
        path = Path(__file__).resolve().parents[1] / 'sim_env/simenv.xml'
        root = ET.parse(path).getroot()
        ns = {'f': 'http://standards.ieee.org/IEEE1516-2010'}
        record = next(node for node in root.findall('.//f:fixedRecord', ns)
                      if node.findtext('f:name', namespaces=ns) == 'NetworkInterface')
        fields = [(field.findtext('f:name', namespaces=ns),
                   field.findtext('f:dataType', namespaces=ns))
                  for field in record.findall('f:field', ns)]
        self.assertEqual(fields, [(name, meta.data_type.__name__)
                                  for name, meta in NetworkInterface.__hla_attr_metas__.items()])

    def test_owned_unit_uses_interfaces_from_hla_discovery(self):
        from sim_env.unit_federate import UnitFederate

        configured = unit_data()
        reflected = UnitData.model_construct_fast(**configured.model_dump_hla())
        self.assertNotIn('olsrv2', reflected.__dict__)
        federate = SimpleNamespace(
            manages=lambda data: True, aquire_attr_ownership=lambda *args: None,
            units={},
            radio_transmitters=SimpleNamespace(get_host_radios=lambda uid: []),
            radio_receivers=SimpleNamespace(get_host_radios=lambda uid: []),
            _try_schedule_unit=lambda unit: None,
        )
        with patch('sim_env.unit_federate.BaseUnit.from_data') as create:
            UnitFederate.after_unit_add(federate, reflected)
            self.assertEqual(reflected.network_interfaces, configured.network_interfaces)
            create.assert_called_once_with(federate, reflected)

    def test_invalid_interface_and_timing(self):
        for changes in (
            {'name': ''}, {'source_address': '10.0.0.3'}, {'addresses': []},
            {'addresses': ['224.0.0.1']}, {'mac': '01:00:00:00:00:01'},
            {'mac': '00:00:00:00:00:00'}, {'addresses': ['10.0.0.1', '10.0.0.1']},
            {'mtu': 67}, {'mtu': 65536}, {'txid': -1},
            {'addresses': ['::1'], 'source_address': '::1'},
        ):
            unit = unit_data(network_interfaces=[interface_config(**changes)])
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                SimulationConfig.validate_network_interfaces(SimpleNamespace(unit_datas=[unit]))
        for changes in ({'hp_jitter': .6}, {'tp_jitter': 2}, {'ht_jitter': -1},
                        {'forward_jitter': float('inf')}, {'control_ip': '10.0.0.1'},
                        {'default_in_metric': 0}, {'will_routing': 16}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                OLSRv2Config(**changes)

    def test_normalization_and_interface_uniqueness(self):
        unit = unit_data(network_interfaces=[interface_config(mac='02:AA:BB:00:00:01')])
        self.assertEqual(unit.network_interfaces[0].mac, '02:AA:BB:00:00:01')
        SimulationConfig.validate_network_interfaces(SimpleNamespace(unit_datas=[unit]))
        self.assertEqual(unit.network_interfaces[0].mac, '02:aa:bb:00:00:01')
        second = interface_config(name='second', txid=11, rxid=21,
            addresses=['10.0.1.1'], source_address='10.0.1.1', mac='02:00:00:00:01:01')
        unit = unit_data(txids=[10, 11], rxids=[20, 21],
                         network_interfaces=[interface_config(), second])
        scene = SimpleNamespace(unit_datas=[unit])
        self.assertIs(SimulationConfig.validate_network_interfaces(scene), scene)
        for changes in ({'name': 'radio'}, {'txid': 10}, {'rxid': 20},
                        {'mac': '02:00:00:00:00:01'},
                        {'addresses': ['10.0.0.2'], 'source_address': '10.0.0.2'}):
            unit = unit_data(txids=[10, 11], rxids=[20, 21],
                             network_interfaces=[interface_config(), second | changes])
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                SimulationConfig.validate_network_interfaces(SimpleNamespace(unit_datas=[unit]))

    def scene(self):
        radio = lambda rid: SimpleNamespace(id=rid, host_uid=1,
            protocol_type=ProtocolType.OLSRv2, freq_band=FrequencyBand(freq_min=1, freq_max=2))
        return SimpleNamespace(
            unit_datas=[unit_data()], radio_transmitters=[radio(10)],
            radio_receivers=[radio(20)], team_configs={Team.Red: TeamConfig(olsrv2_config={})},
        )

    def test_scene_bindings_and_coverage(self):
        scene = self.scene()
        self.assertIs(SimulationConfig.validate_protocol_resources(scene), scene)
        for attribute, value in (('id', 99), ('host_uid', 2),
                                 ('protocol_type', ProtocolType.Base),
                                 ('freq_band', FrequencyBand(freq_min=2, freq_max=3))):
            scene = self.scene()
            setattr(scene.radio_receivers[0], attribute, value)
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                SimulationConfig.validate_protocol_resources(scene)
        scene = self.scene()
        scene.radio_transmitters.append(SimpleNamespace(id=11, host_uid=1,
            protocol_type=ProtocolType.OLSRv2, freq_band=FrequencyBand(freq_min=1, freq_max=2)))
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_cross_node_addresses_and_macs(self):
        second = unit_data(uid=2, txids=[30], rxids=[40],
            network_interfaces=[interface_config(txid=30, rxid=40,
                addresses=['10.0.2.1'], source_address='10.0.2.1', mac='02:00:00:00:02:01')])
        for conflict in ('address', 'mac'):
            scene = self.scene()
            other = second.model_copy(deep=True)
            if conflict == 'address':
                other.network_interfaces[0].addresses = ['10.0.0.1']
                other.network_interfaces[0].source_address = '10.0.0.1'
            else:
                other.network_interfaces[0].mac = '02:00:00:00:00:01'
            scene.unit_datas.append(other)
            for radios, rid in ((scene.radio_transmitters, 30), (scene.radio_receivers, 40)):
                radio = deepcopy(radios[0])
                radio.id, radio.host_uid = rid, 2
                radios.append(radio)
            with self.subTest(conflict=conflict), self.assertRaises(ValueError):
                SimulationConfig.validate_protocol_resources(scene)

    def test_missing_team_config_or_local_interfaces(self):
        scene = self.scene()
        scene.team_configs[Team.Red].olsrv2_config = None
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)
        scene = self.scene()
        scene.unit_datas[0].network_interfaces = []
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_duplicate_radio_identity(self):
        scene = self.scene()
        scene.radio_receivers.append(deepcopy(scene.radio_receivers[0]))
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_declared_unit_radios_and_unique_unit_identity(self):
        for field in ('txids', 'rxids'):
            scene = self.scene()
            setattr(scene.unit_datas[0], field, [])
            with self.subTest(field=field), self.assertRaises(ValueError):
                SimulationConfig.validate_protocol_resources(scene)
        scene = self.scene()
        scene.unit_datas.append(deepcopy(scene.unit_datas[0]))
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_empty_radio_band_rejected(self):
        scene = self.scene()
        scene.radio_transmitters[0].freq_band = FrequencyBand.empty()
        scene.radio_receivers[0].freq_band = FrequencyBand.empty()
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_zero_jitter_remains_valid_with_positive_intervals(self):
        config = OLSRv2Config(hp_jitter=0, ht_jitter=0, tp_jitter=0, tt_jitter=0, forward_jitter=0)
        self.assertGreater(config.hello_parameters.hello_interval, 0)
        self.assertGreater(config.tc_parameters.interval, 0)

    def test_offline_scene_has_82_local_address_configs(self):
        path = Path(__file__).resolve().parents[1] / 'resources/init_envs/offline_41_41.json'
        scene = SimulationConfig.from_env_file(path)
        self.assertEqual(len(scene.unit_datas), 82)
        self.assertEqual(sum(u.team == Team.Red for u in scene.unit_datas), 41)
        self.assertEqual(sum(u.team == Team.Blue for u in scene.unit_datas), 41)
        self.assertTrue(all(u.protocol_types == [ProtocolType.OLSRv2]
                            and len(u.network_interfaces) == 1 for u in scene.unit_datas))
        raw = json.loads(path.read_text())
        self.assertTrue(all('olsrv2_config' in team for team in raw['team_configs'].values()))
        self.assertTrue(all('olsrv2' not in unit for unit in raw['unit_datas']))
