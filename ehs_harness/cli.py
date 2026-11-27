"""Command-line interface for the reviewed EHS photo-to-DOCX workflow."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .core import ingest, load_manifest, review_item, export_reviewed_docx
from .vision import analyze_vision
from .law import verify_law_catalog
from .benchmark import prepare_legacy_benchmark, benchmark_summary
from .agent import plan_agent, run_agent, agent_summary, export_agent_review, run_pipeline


def main() -> None:
    p = argparse.ArgumentParser(description='EHS Inspector Agent Harness v0.2 - no automatic compliance decisions')
    sub = p.add_subparsers(dest='command', required=True)
    sp = sub.add_parser('ingest', help='Parse inspection tables and extract row-linked photos from DOCX')
    sp.add_argument('--input', required=True)
    sp.add_argument('--workspace', required=True)
    sp = sub.add_parser('status', help='List image coverage, pending review, and model status')
    sp.add_argument('--workspace', required=True)
    sp = sub.add_parser('vision', help='Run optional OpenAI-compatible multimodal API (no default calls)')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--base-url', default='')
    sp.add_argument('--model', default='')
    sp.add_argument('--allow-remote', action='store_true', help='Explicitly authorize remote image transmission')
    sp = sub.add_parser('law-match', help='Match against manually verified local clause catalog (never online auto-trust)')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--catalog', required=True)
    sp.add_argument('--inspection-date', required=True, help='YYYY-MM-DD')
    sp = sub.add_parser('review', help='Human reviewer confirms a specific item')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--item', required=True)
    sp.add_argument('--decision', choices=['符合','不符合','不适用','待核实'], required=True)
    sp.add_argument('--reviewer', default='')
    sp.add_argument('--notes', default='')
    sp.add_argument('--override-reason', default='')
    sp = sub.add_parser('export', help='Export a NEW DOCX after human decisions; source remains unchanged')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--out', required=True)
    sp.add_argument('--allow-zero-reviewed', action='store_true')
    sp = sub.add_parser('benchmark-prepare', help='Prepare blind photo-only benchmark from a legacy 3-column risk register')
    sp.add_argument('--input', required=True)
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--answers', required=True, help='Store historical answer key OUTSIDE workspace')
    sp = sub.add_parser('benchmark-status', help='Summarize photo coverage, NOT model accuracy')
    sp.add_argument('--workspace', required=True)
    sp = sub.add_parser('agent-plan', help='Plan the dual-channel photo inspection, without any model inference')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--checks', default='', help='Optional local checklist JSON')
    sp = sub.add_parser('agent-run', help='Run scene scan, open vision, and checklist-guided vision')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--base-url', default='')
    sp.add_argument('--model', default='')
    sp.add_argument('--checks', default='', help='Optional local checklist JSON')
    sp.add_argument('--allow-remote', action='store_true', help='Requires customer authorization')
    sp.add_argument('--item', default='', help='Inspect just one evidence-linked row')
    sp.add_argument('--max-items', type=int, default=0, help='Limit inference costs for pilot')
    sp.add_argument('--rerun', action='store_true', help='Recheck already completed items')
    sp = sub.add_parser('agent-status', help='Agent progress without invented precision metrics')
    sp.add_argument('--workspace', required=True)
    sp = sub.add_parser('agent-review-export', help='Export an editable JSON review queue, NOT final findings')
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--out', required=True)
    sp = sub.add_parser('agent-pilot', help='Single-step workflow: intake, dual-channel analysis (optional), review queue')
    sp.add_argument('--input', required=True)
    sp.add_argument('--workspace', required=True)
    sp.add_argument('--mode', choices=['inspection', 'benchmark'], default='inspection')
    sp.add_argument('--answers', default='', help='Benchmark answer file OUTSIDE workspace')
    sp.add_argument('--base-url', default='')
    sp.add_argument('--model', default='')
    sp.add_argument('--checks', default='')
    sp.add_argument('--item', default='')
    sp.add_argument('--max-items', type=int, default=0)
    sp.add_argument('--allow-remote', action='store_true')
    sp.add_argument('--rerun', action='store_true')
    args = p.parse_args()
    if args.command == 'agent-pilot':
        result = run_pipeline(args.input, args.workspace, mode=args.mode,
            answers_path=args.answers, base_url=args.base_url, model=args.model,
            allow_remote=args.allow_remote, checks_path=args.checks,
            only_item=args.item, max_items=args.max_items, rerun=args.rerun)
    elif args.command == 'agent-plan':
        result = plan_agent(args.workspace, args.checks)
    elif args.command == 'agent-run':
        result = run_agent(args.workspace, base_url=args.base_url, model=args.model,
            allow_remote=args.allow_remote, checks_path=args.checks,
            only_item=args.item, max_items=args.max_items, rerun=args.rerun)
    elif args.command == 'agent-status':
        result = agent_summary(args.workspace)
    elif args.command == 'agent-review-export':
        result = export_agent_review(args.workspace, args.out)
    elif args.command == 'benchmark-prepare':
        result = prepare_legacy_benchmark(args.input, args.workspace, args.answers)
    elif args.command == 'benchmark-status':
        result = benchmark_summary(args.workspace)
    elif args.command == 'ingest':
        data = ingest(args.input, args.workspace)
        result = {'items': len(data['items']), 'check_tables': len(data['tables']),
                  'evidence_images': sum(len(i['evidence']) for i in data['items']),
                  'workspace': str(Path(args.workspace).resolve())}
    elif args.command == 'status':
        data = load_manifest(Path(args.workspace))
        result = {'items': len(data['items']),
                  'with_photos': sum(bool(i['evidence']) for i in data['items']),
                  'evidence_images': sum(len(i['evidence']) for i in data['items']),
                  'reviewed': sum(i['human_review']['decision'] != '待核实' for i in data['items']),
                  'vision_candidates': sum(len(i['vision']['observations']) for i in data['items']),
                  'needs_legal_verification': sum(i['legal_validation']['status'] != 'VERIFIED' for i in data['items'])}
    elif args.command == 'vision':
        result = analyze_vision(args.workspace, base_url=args.base_url, model=args.model,
                                allow_remote=args.allow_remote)
    elif args.command == 'law-match':
        result = verify_law_catalog(args.workspace, args.catalog, args.inspection_date)
    elif args.command == 'review':
        item = review_item(args.workspace, args.item, args.decision, args.reviewer,
                           args.notes, args.override_reason)
        result = {'item_id': item['item_id'], 'human_review': item['human_review']}
    else:
        result = export_reviewed_docx(args.workspace, args.out, args.allow_zero_reviewed)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
