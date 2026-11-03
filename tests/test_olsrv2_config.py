import unittest
from copy import deepcopy
from types import SimpleNamespace

from pydantic import ValidationError

from sim_env.common import ProtocolType, Team
from sim_env.protocols.olsrv2.config import OLSRv2NetworkConfig, OLSRv2NodeConfig
from sim_env.schemas.config import SimulationConfig, TeamConfig
from sim_env.radios import FrequencyBand


def node_config():
    return dict(originator='10.0.0.1', interfaces={
        'radio': dict(txid=10, rxid=20, addresses=['10.0.0.1', '10.0.0.2'],
                      source_address='10.0.0.1', mac='02:00:00:00:00:01'),
    })


class OLSRv2ConfigTests(unittest.TestCase):
    def test_defaults_and_json_roundtrip(self):
        plan = OLSRv2NetworkConfig(nodes={1: node_config()})
        self.assertEqual(OLSRv2NodeConfig(**(node_config() | {'will_routing': 15})).will_routing, 15)
        self.assertEqual(plan.mtu, 1500)
        self.assertEqual(plan.nodes[1].hello_parameters.hello_interval, 2)
        self.assertEqual(plan.nodes[1].tc_parameters.interval, 5)
        self.assertEqual(OLSRv2NetworkConfig.model_validate_json(plan.model_dump_json()), plan)

    def test_invalid_interface_and_timing(self):
        for changes in (
            {'source_address': '10.0.0.3'}, {'addresses': []},
            {'addresses': ['224.0.0.1']}, {'mac': '01:00:00:00:00:01'},
            {'mac': '00:00:00:00:00:00'}, {'addresses': ['10.0.0.1', '10.0.0.1']},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                data = node_config()
                data['interfaces']['radio'].update(changes)
                OLSRv2NodeConfig(**data)
        for changes in ({'hp_jitter': .6}, {'tp_jitter': 2}, {'ht_jitter': -1},
                        {'forward_jitter': float('inf')}, {'originator': '127.0.0.1'},
                        {'default_in_metric': 0}, {'will_routing': 16}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                OLSRv2NodeConfig(**(node_config() | changes))

    def test_radio_and_address_reuse_rejected(self):
        data = node_config()
        data['interfaces']['second'] = deepcopy(data['interfaces']['radio'])
        with self.assertRaises(ValidationError):
            OLSRv2NodeConfig(**data)
        with self.assertRaises(ValidationError):
            OLSRv2NetworkConfig(nodes={1: node_config(), 2: node_config()})
        for mtu in (67, 65536):
            with self.assertRaises(ValidationError):
                OLSRv2NetworkConfig(nodes={1: node_config()}, mtu=mtu)

    def scene(self, **changes):
        radio = lambda rid: SimpleNamespace(id=rid, host_uid=1,
            protocol_type=ProtocolType.OLSRv2, freq_band=FrequencyBand(freq_min=1, freq_max=2))
        return SimpleNamespace(
            unit_datas=[SimpleNamespace(uid=1, team=Team.Red, txids=[10], rxids=[20])],
            radio_transmitters=[radio(10)], radio_receivers=[radio(20)],
            team_configs={Team.Red: TeamConfig(olsrv2=OLSRv2NetworkConfig(nodes={1: node_config()}))},
            **changes,
        )

    def test_scene_bindings_and_coverage(self):
        scene = self.scene()
        self.assertIs(SimulationConfig.validate_protocol_resources(scene), scene)
        for attribute, value in (('id', 99), ('host_uid', 2),
                                 ('protocol_type', ProtocolType.Base), ('freq_band', FrequencyBand(freq_min=2, freq_max=3))):
            scene = self.scene()
            setattr(scene.radio_receivers[0], attribute, value)
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                SimulationConfig.validate_protocol_resources(scene)
        scene = self.scene()
        scene.radio_transmitters.append(SimpleNamespace(id=11, host_uid=1,
            protocol_type=ProtocolType.OLSRv2, freq_band=FrequencyBand(freq_min=1, freq_max=2)))
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)

    def test_tdma_rejected(self):
        with self.assertRaises(ValidationError):
            TeamConfig(olsrv2=OLSRv2NetworkConfig(nodes={1: node_config()}), tdma={
                ProtocolType.OLSRv2: dict(epoch=1, slot_duration=.125, slots=[1]),
            })

    def test_multiple_interfaces_and_cross_node_originator(self):
        data = node_config()
        data['interfaces']['second'] = dict(txid=11, rxid=21, addresses=['10.0.1.1'],
            source_address='10.0.1.1', mac='02:00:00:00:01:01')
        self.assertEqual(len(OLSRv2NodeConfig(**data).interfaces), 2)
        other = node_config()
        other['originator'] = '10.0.0.2'
        other['interfaces']['radio'].update(txid=30, rxid=40, addresses=['10.0.2.1'],
            source_address='10.0.2.1', mac='02:00:00:00:02:01')
        with self.assertRaises(ValidationError):
            OLSRv2NetworkConfig(nodes={1: data, 2: other})

    def test_wrong_team_and_missing_plan(self):
        scene = self.scene()
        scene.unit_datas[0].team = Team.Blue
        with self.assertRaises(ValueError):
            SimulationConfig.validate_protocol_resources(scene)
        scene = self.scene()
        scene.team_configs[Team.Red].olsrv2 = None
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
        node = OLSRv2NodeConfig(**(node_config() | dict(
            hp_jitter=0, ht_jitter=0, tp_jitter=0, tt_jitter=0, forward_jitter=0)))
        self.assertGreater(node.hello_parameters.hello_interval, 0)
        self.assertGreater(node.tc_parameters.interval, 0)
