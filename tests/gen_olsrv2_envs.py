"""Generate the 82-node OLSRv2 control scene, overwriting offline_41_41.json.

Uses only the standard library; importing this module does not write any files.
Run from any directory with ``uv run python tests/gen_olsrv2_envs.py``.
Runtime scenes contain at least 82 units; small topologies belong in unit tests.
"""

from copy import deepcopy
import json
from pathlib import Path


ENV_DIR = Path(__file__).resolve().parents[1] / "resources" / "init_envs"
PROTOCOL = "OLSRv2"


def make_scene(template: dict) -> dict:
    if len(template['unit_datas']) < 82:
        raise ValueError('OLSRv2 runtime scenes require at least 82 units')
    scene = deepcopy(template)
    scene.update(
        radio_transmitters=[],
        radio_receivers=[],
        radio_paths=[],
        team_configs={},
        antenna_patterns=[{"discriminant": "OmniDirectional", "value": {"gain": 0.0}}],
        enable_protocol_sim=False,
        random_seed=42,
    )
    for team_index, team in enumerate(("Red", "Blue"), start=1):
        team_units = [unit for unit in scene["unit_datas"] if unit["team"] == team]
        if not team_units:
            continue
        team_config = template["team_configs"][team]
        band = deepcopy(team_config["networking_freq_band"])
        scene["team_configs"][team] = {
            "olsrv2_config": deepcopy(team_config.get("olsrv2_config") or {}),
            "networking_freq_band": band,
            "freq_ranges": [{
                "name": f"OLSRV2_{team.upper()}",
                **band,
                "protocol_type": PROTOCOL,
                "split_interval": band["freq_max"] - band["freq_min"],
                "n_split": 1,
            }],
        }
        for index, unit in enumerate(team_units, start=1):
            uid = unit["uid"]
            unit.update(type="Base", state="Idle", protocol_types=[PROTOCOL],
                        txids=[uid], rxids=[uid], target=deepcopy(unit["pose"]))
            address = f"10.{team_index}.0.{index}"
            unit["network_interfaces"] = [{
                "name": "radio0",
                "txid": uid,
                "rxid": uid,
                "addresses": [address],
                "source_address": address,
                "mac": f"02:00:{team_index:02x}:00:00:{index:02x}",
                "mtu": 1500,
            }]
            radio = {"host_uid": uid, "id": uid, "protocol_type": PROTOCOL,
                     "freq_band": deepcopy(band), "antenna_pattern": 0}
            scene["radio_receivers"].append(deepcopy(radio))
            scene["radio_transmitters"].append({
                **radio, "transmitted_power": 30.0, "modulation_type": "BPSK",
            })
    return scene


def main() -> None:
    template = json.loads((ENV_DIR / "offline_41_41.json").read_text(encoding="utf-8"))
    (ENV_DIR / 'offline_41_41.json').write_text(
        json.dumps(make_scene(template), indent=4, ensure_ascii=False) + '\n', encoding='utf-8',
    )


if __name__ == "__main__":
    main()
