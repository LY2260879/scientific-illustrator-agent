"""Public fixture, clean-install diagnostics and scientific content protection."""
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'examples'), str(ROOT/'src')]
from artwork_execution import prepare_artwork
from hello_illustrator import environment
from render_artwork import render_artwork
from renderer.delivery_audit import check_receipt, verify_delivery
from test_component_appearance_connections import plan_for_process, process

PLAN = ROOT/'docs/examples/water.plan.json'
DESKTOP = pytest.mark.skipif(os.environ.get('ILLUSTRATOR_INTEGRATION') != '1',
                             reason='Requires interactive Illustrator')


def read_plan():
    return json.loads(PLAN.read_text(encoding='utf-8'))


def test_installation_mismatch_is_actionable(tmp_path):
    (tmp_path/'SKILL.md').write_text('Version 0.4.0.')
    (tmp_path/'pyproject.toml').write_text('version = "0.5.0"')
    with pytest.raises(ValueError, match='Version mismatch'):
        environment(tmp_path)


def test_environment_names_missing_import(monkeypatch):
    def missing(name):
        raise ImportError(name)
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr('hello_illustrator.import_module', missing)
    with pytest.raises(RuntimeError, match='win32com.client.*requirements.txt'):
        environment()


def test_water_plan_matches_regression_and_protects_every_label():
    scene, plan = process(), read_plan()
    prepared = prepare_artwork(scene, PLAN)
    assert not prepared.applicability['issues']
    labels = {'SCI_TEXT_'+i['id']: i['text'] for i in scene['items'] if i['kind']=='text'}
    protected = {}
    for part in plan['parts']:
        for feature in part['protected_features']:
            protected[feature['native_name']] = feature['text']
        part['protected_features'] = []
    assert protected == labels and len(labels) == 8
    assert plan == plan_for_process(scene)


@pytest.mark.parametrize('wrong', ['Absorption column', 'Adsorption column ', 'Adsorption column (mg/L)'])
def test_protected_label_changes_rejected_before_com(wrong):
    scene = process()
    next(i for i in scene['items'] if i['id']=='ColumnLabel')['text'] = wrong
    with pytest.raises(ValueError, match='PROTECTED_TEXT_CHANGED.*ColumnLabel'):
        prepare_artwork(scene, PLAN)


def test_incomplete_plan_still_requires_review(tmp_path):
    raw = read_plan()
    next(p for p in raw['parts'] if p['entity_id']=='Column')['foreground_occluders'] = []
    plan = tmp_path/'partial.json'
    plan.write_text(json.dumps(raw))
    findings = prepare_artwork(process(), plan).applicability['issues']
    assert [(f['code'],f['severity']) for f in findings] == [
        ('SCENE_OCCLUSION_NOT_IN_PLAN', 'REVIEW_REQUIRED')]


def test_unresolved_or_misassigned_label_is_rejected(tmp_path):
    raw = read_plan()
    p = next(p for p in raw['parts'] if p['entity_id']=='ColumnLabel')
    p['protected_features'][0]['native_name'] = 'SCI_TEXT_Title'
    plan = tmp_path/'wrong.json'
    plan.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match='PROTECTED_FEATURE_UNRESOLVED'):
        prepare_artwork(process(), plan)


@DESKTOP
def test_saved_water_and_changed_input(tmp_path):
    scene = process()
    ai = tmp_path/'water.ai'
    result = render_artwork(scene, ai, delivery_plan=PLAN, close_after_render=True)
    assert result['delivery_status']=='PASSED', result['delivery_issues']
    receipt = check_receipt(ai, PLAN)
    prepare_artwork(scene, PLAN).check_source(receipt)
    assert receipt['coverage']==dict(planned=18, resolved=18, native_leaves=37, mapped_leaves=37)
    assert len(receipt['probe_results']) == 40 and receipt['native']['counts']['text']==8
    scene['components']['instances'][1]['overrides']['radius'] = 1.05
    with pytest.raises(ValueError, match='source_sha256'):
        prepare_artwork(scene, PLAN).check_source(receipt)


@DESKTOP
def test_external_saved_wrong_process_fails_native_readback(tmp_path):
    scene = process()
    next(i for i in scene['items'] if i['id']=='ColumnLabel')['text'] = 'Absorption column'
    ai = tmp_path/'wrong.ai'
    # A file created outside the planned workflow still has to pass the native audit.
    render_artwork(scene, ai, close_after_render=True)
    report = verify_delivery(ai, PLAN)
    assert report['status']=='FAILED'
    assert any(i['code']=='PROTECTED_TEXT_CHANGED' and i['part']=='ColumnLabel/art'
               for i in report['issues'])
    with pytest.raises(ValueError, match='has not passed'):
        check_receipt(ai, PLAN)
