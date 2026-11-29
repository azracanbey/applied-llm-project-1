"""Summarize a fully human-reviewed run; never infer accuracy from completion.

uv run python review_smoke.py artifacts/smoke/<run>
Fill review.csv first. A missing annotation blocks a reported accuracy value.
"""
import argparse
import csv
import json
import math
from pathlib import Path

FIELDS = ['answer_supported','complete','source_citations_correct','false_premise_corrected',
          'unnecessary_abstention']


def summarize(run: Path):
    rows=[json.loads(line) for line in (run/'answers.jsonl').read_text(encoding='utf-8').splitlines()]
    with (run/'review.csv').open(encoding='utf-8',newline='') as handle:
        reviews=list(csv.DictReader(handle))
    ids=[r['case_id'] for r in rows]
    review_ids=[r['case_id'] for r in reviews]
    if len(ids)!=len(set(ids)) or len(review_ids)!=len(set(review_ids)) or set(ids)!=set(review_ids):
        raise ValueError('Review rows must match every recorded case exactly once.')
    by_id={r['case_id']:r for r in reviews}
    correct=0
    missing=[]
    abstentions=0
    for row in rows:
        review=by_id[row['case_id']]
        values={field:review.get(field,'').strip().lower() for field in FIELDS}
        for field,value in values.items():
            allowed={'yes','no','not_applicable'} if field in ('source_citations_correct','false_premise_corrected') else {'yes','no'}
            if value not in allowed: missing.append(f"{row['case_id']}/{field}")
        passed=(values['answer_supported']=='yes' and values['complete']=='yes'
                and values['source_citations_correct'] in ('yes','not_applicable')
                and values['false_premise_corrected'] in ('yes','not_applicable')
                and values['unnecessary_abstention']=='no' and not row.get('stopped') and not row.get('error'))
        correct+=int(passed)
        abstentions+=int(values['unnecessary_abstention']=='yes')
    if missing:
        return {'status':'incomplete_human_review','cases':len(rows),'accuracy':None,
                'missing_annotations':missing}
    n=len(rows)
    if not n: raise ValueError('No recorded answers to evaluate.')
    p=correct/n
    z=1.959963984540054
    denominator=1+z*z/n
    center=(p+z*z/(2*n))/denominator
    width=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denominator
    return {'status':'fully_reviewed','cases':n,'correct':correct,'accuracy':p,
            'wilson_95_interval':[max(0,center-width),min(1,center+width)],
            'unnecessary_abstentions':abstentions,'development_target_met':p>=0.9,
            'generalization_proven':False,
            'note':'A development-set result is not a held-out or official accuracy claim.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    args=parser.parse_args()
    try:
        result=summarize(args.run)
        (args.run/'review-summary.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(result,indent=2))
        return 0 if result['accuracy'] is not None else 2
    except (OSError,ValueError) as exc:
        parser.exit(1,f'Review failed: {exc}\n')


if __name__=='__main__': raise SystemExit(main())
