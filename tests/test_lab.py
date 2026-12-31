"""Photoreactor component regression without a desktop or input bitmap."""
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]
from layout import lab
from swarm_primitives import validate_scene, plan_primitive_waves


def test_placement_and_ports():
    one, two = [], []
    a = lab.gas_bottle(lab.Part(one, "A", 10, 20), 140, 400, "#127EC0", "He")
    b = lab.gas_bottle(lab.Part(two, "B", 30, 40), 70, 200, "#BC5612", "Ar")
    assert b == [30+(a[0]-10)/2, 40+(a[1]-20)/2]
    assert len(one) == len(two)
    assert next(o['text'] for o in two if o['kind']=='text') == 'Ar'
    assert one[3]['width'] == 2*two[3]['width']
    with pytest.raises(ValueError):
        lab.gas_bottle(lab.Part([], "Short"), 120, 30, "#456789", "Air")


def test_instruments():
    items = []
    a = lab.controller(lab.Part(items, 'Meter', 80, 80, .8), 'Flow')
    assert a['aux'] == [180, 195.2]
    assert len(set(map(tuple, a['inputs']))) == 4
    lab.vessel(lab.Part(items, 'Vessel', 400, 120), 51, 130, .42)
    lab.uv_lamp(lab.Part(items, 'Lamp', 600, 150), 8)
    lab.reactor(lab.Part(items, 'Cell', 100, 375), 500, 180)
    lab.chromatograph(lab.Part(items, 'Detector', 50, 700))
    lab.power_supply(lab.Part(items, 'Source', 500, 700), 'I', 'V')
    art = dict(width=850, height=1024, items=items)
    validate_scene(art)
    waves = plan_primitive_waves(art, 12)
    assert sorted(i for wave in waves for job in wave for i in job['indices']) == list(range(len(items)))
    with pytest.raises(ValueError):
        lab.vessel(lab.Part([], 'Empty'), 50, 100, 1.2)
    with pytest.raises(ValueError):
        lab.molecule(lab.Part([], 'Invalid'), [(0, 0, 5, '#FF0000')], [(0, 1)])
