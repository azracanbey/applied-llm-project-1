"""Independent manual cases, separate from the official practice/expected files.

uv run python smoke_test.py --check-only
uv run python smoke_test.py

This records real model outputs for human review. Completion is not accuracy.
It never feeds categories or desired answers to the assistant.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import csv
from pathlib import Path
import sys

import config
from src.application.assistant import open_assistant
from src.presentation.batch import cost_estimate

CASE_DIR = config.ROOT / 'tests' / 'manual'
OUTPUT_DIR = config.ROOT / 'artifacts' / 'smoke'


def load_cases():
    with (CASE_DIR / 'standalone.csv').open(encoding='utf-8', newline='') as handle:
        cases = list(csv.DictReader(handle))
    scenarios = json.loads((CASE_DIR / 'conversations.json').read_text(encoding='utf-8'))
    ids = [case['question_id'] for case in cases]
    if len(ids) != len(set(ids)) or any(not c['question'].strip() for c in cases):
        raise ValueError('Standalone cases need unique ids and nonempty questions.')
    scenario_ids = [scenario['scenario_id'] for scenario in scenarios]
    if len(scenario_ids) != len(set(scenario_ids)) or any(not s['turns'] for s in scenarios):
        raise ValueError('Conversation scenarios need unique ids and nonempty turns.')
    return cases, scenarios


async def run(cases, scenarios):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = OUTPUT_DIR / stamp
    output.mkdir(parents=True)
    summary = {
        'status': 'running', 'started_at_utc': stamp,
        'model': config.CHAT_MODEL, 'embedding_model': config.EMBED_MODEL,
        'retrieval': {'algorithm': config.RETRIEVAL_ALGORITHM, 'k': config.RETRIEVAL_K,
                      'fetch_k': config.RETRIEVAL_FETCH_K, 'lambda_mult': config.RETRIEVAL_LAMBDA_MULT,
                      'bm25_k1': config.BM25_K1, 'bm25_b': config.BM25_B,
                      'rrf_constant': config.RRF_CONSTANT, 'dense_weight': config.RRF_DENSE_WEIGHT,
                      'lexical_weight': config.RRF_LEXICAL_WEIGHT},
        'preserve_exact_course_codes': config.RETRIEVAL_PRESERVE_COURSE_CODES,
        'record_checks_enabled': config.ENABLE_RECORD_CHECKS,
        'code_sha256': {str(p.relative_to(config.ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in [config.ROOT / 'config.py', *(config.ROOT / 'src').rglob('*.py')]},
        'recorded_answers': 0, 'stopped_answers': 0, 'errored_answers': 0,
        'semantic_accuracy': 'not_scored_requires_human_review',
    }
    review_rows = []
    try:
        async with open_assistant() as assistant:
            with (output / 'answers.jsonl').open('w', encoding='utf-8') as handle:
                async def record(question, case_id, category, history=None):
                    result = await assistant.answer(question, history)
                    row = {'case_id': case_id, 'category': category, 'question': question,
                           **result.model_dump()}
                    handle.write(json.dumps(row, ensure_ascii=False) + '\n')
                    handle.flush()
                    summary['recorded_answers'] += 1
                    summary['stopped_answers'] += int(result.stopped)
                    summary['errored_answers'] += int(result.error is not None)
                    review_rows.append({'case_id': case_id, 'question': question, 'category': category,
                                        'evidence_sufficient': '', 'answer_supported': '', 'complete': '',
                                        'source_citations_correct': '',
                                        'false_premise_corrected': '', 'unnecessary_abstention': '', 'notes': ''})
                    print(f"{case_id}: {'ERROR' if result.error else 'STOPPED' if result.stopped else 'completed (unscored)'}", flush=True)
                    if result.error:
                        raise RuntimeError(result.error)

                for case in cases:
                    # Only question text enters the assistant; category is for review.
                    await record(case['question'], case['question_id'], case['category'])
                for scenario in scenarios:
                    history = []
                    for turn, question in enumerate(scenario['turns'], 1):
                        await record(question, f"{scenario['scenario_id']}/{turn}", 'conversation', history)
            summary['input_tokens'] = assistant.input_tokens
            summary['output_tokens'] = assistant.output_tokens
            model, cost = cost_estimate(assistant.input_tokens, assistant.output_tokens)
            summary['hypothetical_price_model'] = model
            summary['hypothetical_cost_usd'] = cost
            summary['status'] = 'completed_unscored'
    except Exception as exc:
        summary['status'] = 'runtime_error'
        summary['error'] = str(exc)
        raise
    finally:
        (output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        if review_rows:
            with (output / 'review.csv').open('w', encoding='utf-8', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=list(review_rows[0]))
                writer.writeheader()
                writer.writerows(review_rows)
        print(f'Outputs: {output}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--case', action='append', default=[], help='Run only these standalone case ids; repeat as needed')
    parser.add_argument('--scenario', action='append', default=[], help='Run only these conversation ids; repeat as needed')
    args = parser.parse_args()
    try:
        cases, scenarios = load_cases()
        if args.case or args.scenario:
            unknown_cases = set(args.case) - {case['question_id'] for case in cases}
            unknown_scenarios = set(args.scenario) - {scenario['scenario_id'] for scenario in scenarios}
            if unknown_cases or unknown_scenarios:
                raise ValueError(f'Unknown case/scenario ids: {sorted(unknown_cases | unknown_scenarios)}')
            cases = [case for case in cases if case['question_id'] in args.case]
            scenarios = [scenario for scenario in scenarios if scenario['scenario_id'] in args.scenario]
        print(f'{len(cases)} standalone questions; {len(scenarios)} conversations; '
              f"{sum(len(s['turns']) for s in scenarios)} conversation turns.")
        if args.check_only:
            print('Case files validated. No model calls made.')
        else:
            asyncio.run(run(cases, scenarios))
        return 0
    except Exception as exc:
        print(f'Smoke test failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
