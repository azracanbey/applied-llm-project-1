"""Answer an arbitrary question CSV: uv run python batch.py <file.csv>."""
import argparse
import asyncio
import csv
import json
from pathlib import Path
import sys
import config
from src.application.assistant import open_assistant
from src.domain.schemas import AnswerRecord


def cost_estimate(input_tokens: int, output_tokens: int) -> tuple[str, float]:
    prices = json.loads(config.PRICES_FILE.read_text(encoding='utf-8'))
    model = config.PRICE_MODEL or prices['default']
    price = prices['models'][model]
    return model, (input_tokens * price['input'] + output_tokens * price['output']) / 1_000_000


async def run(path: Path, *, output_path: Path | None = None, stop_on_error: bool = False) -> None:
    output_path = config.ANSWERS_FILE if output_path is None else output_path
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        if not {'question_id', 'question'}.issubset(reader.fieldnames or []):
            raise ValueError('CSV must contain question_id and question columns.')
        rows = list(reader)
    # One server/session per run; a fresh conversation for every question.
    run_error = None
    async with open_assistant() as assistant:
        with output_path.open('w', encoding='utf-8') as output:
            for number, row in enumerate(rows, 1):
                result = await assistant.answer(row['question'])
                record = AnswerRecord(question_id=row['question_id'], **result.model_dump())
                output.write(record.model_dump_json() + '\n')
                output.flush()
                if stop_on_error and result.error:
                    run_error = f"{row['question_id']}: {result.error}"
                    break
                print(f"Answered {number}/{len(rows)}: {row['question_id']}", flush=True)
    if run_error:
        raise RuntimeError(run_error)
    model, cost = cost_estimate(assistant.input_tokens, assistant.output_tokens)
    print(f'Input tokens: {assistant.input_tokens}; output tokens: {assistant.output_tokens}')
    print(f'Estimated commercial cost ({model}, USD): ${cost:.6f}')
    print(f'Answers saved: {output_path}')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    args = parser.parse_args()
    try:
        asyncio.run(run(args.file))
        return 0
    except Exception as exc:
        print(f'Batch failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
