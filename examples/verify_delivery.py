"""Inspect the saved AI or check its versioned, hash-bound delivery receipt."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))

from models.delivery_plan import CAPABILITIES, DeliveryPlan
from layout.capability_preflight import CAPABILITY_REQUIREMENTS, recommend
from renderer.delivery_audit import PASSED, REVIEW, audit_path, check_receipt, read_json, verify_delivery


def run_delivery(ai, plan, *, entry=None, bindings=None, report=None, evidence_dir=None):
    result = verify_delivery(ai, plan, runtime_entry=entry, execution=bindings, report_path=report,
                             evidence_dir=evidence_dir)
    print(json.dumps(dict(status=result['status'], audit=str(report or audit_path(Path(ai).resolve())),
                          issues=result['issues']), ensure_ascii=True))
    return {PASSED: 0, REVIEW: 2}.get(result['status'], 1)


def arrow_plan_hints(scene, plan):
    """A native preset or a single outline has no separate arrowhead group."""
    from layout.artwork import prepare_arrow
    selectors = {n for part in plan.parts for n in part.native_names}
    hints = []
    for item in scene['items']:
        if item['kind'] != 'arrow':
            continue
        arrow = prepare_arrow(item)
        shaft, group = 'SCI_PATH_' + item['id'], 'SCI_ARROW_' + item['id']
        if shaft in selectors and group not in selectors and arrow.get('geometry', {}).get('shaft'):
            condition = 'If the native preset falls back to geometry, ' if arrow['attempt_native'] else ''
            hints.append(f'{condition}select {group} to include separate heads with {shaft}.')
    return hints


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command', required=True)
    catalog = modes.add_parser('catalog', help='Find existing construction capabilities before planning')
    catalog.add_argument('--geometry')
    catalog.add_argument('--capability',choices=sorted(CAPABILITIES))
    candidate = modes.add_parser('recommend',help='Evaluate observations before selecting drawing geometry')
    candidate.add_argument('facts',type=Path)
    preflight = modes.add_parser('plan', help='Validate a plan and list eligible existing capabilities')
    preflight.add_argument('plan', type=Path)
    preflight.add_argument('--scene',type=Path,help='Evaluate an Artwork source before Illustrator')
    for mode in ('verify', 'check'):
        sub = modes.add_parser(mode)
        sub.add_argument('ai', type=Path)
        sub.add_argument('plan', type=Path)
        sub.add_argument('--report', type=Path)
        if mode == 'verify':
            sub.add_argument('--evidence-dir',type=Path,help='Preserve the localized Illustrator residue probe images in a new directory')
        else:
            sub.add_argument('--scene',type=Path,help='Verify the original Artwork source against the execution record')
    args = parser.parse_args()
    try:
        if args.command == 'catalog':
            result = {k:dict(v,applicability=CAPABILITY_REQUIREMENTS[k]) if k in CAPABILITY_REQUIREMENTS else v
                      for k,v in CAPABILITIES.items()
                      if (not args.geometry or args.geometry in v['geometries'])
                      and (not args.capability or args.capability==k)}
            print(json.dumps(result, indent=2))
        elif args.command == 'recommend':
            print(json.dumps(recommend(read_json(args.facts)),indent=2,ensure_ascii=True))
        elif args.command == 'plan':
            plan = DeliveryPlan.parse(read_json(args.plan))
            eligible = {p.key:[k for k,v in CAPABILITIES.items() if p.geometry in v['geometries']] for p in plan.parts}
            if args.scene:
                from artwork_execution import prepare_artwork
                prepared = prepare_artwork(read_json(args.scene),args.plan)
                print(json.dumps(dict(eligible=eligible,source_sha256=prepared.source_sha256,
                                      arrow_hints=arrow_plan_hints(prepared.scene, plan),
                                      applicability=prepared.applicability),indent=2))
                return 2 if prepared.applicability['issues'] else 0
            print(json.dumps(eligible,indent=2))
        elif args.command == 'verify':
            return run_delivery(args.ai, args.plan, report=args.report, evidence_dir=args.evidence_dir)
        else:
            receipt = check_receipt(args.ai, args.plan, args.report)
            if args.scene:
                from artwork_execution import prepare_artwork
                prepared = prepare_artwork(read_json(args.scene),args.plan)
                prepared.check_source(receipt)
                print('Verified original Artwork source, compiled scene and runtime bindings')
            print('PASSED: receipt and current AI/plan match')
        return 0
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
