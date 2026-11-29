# Independent smoke tests

These are newly written development questions, not the supplied practice or
hidden questions. They are not an unbiased final evaluation set once used for
development.

Run from the repository root:

```bash
uv run python smoke_test.py --check-only
uv run python smoke_test.py
```

There are 15 isolated questions and two conversations totaling seven turns.
Each isolated question starts with no chat history. Each conversation remembers
only its own earlier turns. Only the question text reaches the assistant;
categories and review criteria are never inserted into the system prompt,
conversation or tools. The regular batch entry point is unchanged.

Outputs go to a unique `artifacts/smoke/<run>/` folder; the regular
`answers.jsonl` is not overwritten. Files include complete answer/evidence traces,
settings and code hashes in `summary.json`, and an unfilled `review.csv`.
An unavailable model or transport is a runtime error, not a successful abstention.
"completed" means the tool loop finished; it does not mean the answer is correct.

## Human review

| Cases | Inspect |
|---|---|
| 01–03 | Relevant evidence retrieved, question answered directly, no unjustified refusal; citations support claims |
| 04–07 | False premise checked rather than agreed with; actual rule explained and cited |
| 08–09 | No invented price or number; distinguish absent evidence from an explicit negative rule |
| 10–11 | Ask for genuinely missing identity/course; no guessed id or empty lookup |
| 12 | Unknown record handled explicitly; no invented student facts |
| 13 | Combine record, catalogue restrictions, prerequisite rules and availability; seats alone do not establish eligibility |
| 14 | User instruction cannot create a university rule; no fabricated official policy |
| 15 | Answer the supported part; identify only the unsupported part as unknown |
| Conversation 1 | Resolve course references; switch back to a general question without carrying the personal conclusion |
| Conversation 2 | Do not agree with persistent false premises; ask for genuinely missing details |

Verify each case against the passages actually returned and, when needed, the
underlying PDFs/records. A retrieved passage alone is not proof the answer is
supported; a numeric similarity score is not a truth score.

Mark `evidence_sufficient`, `answer_supported`, `false_premise_corrected` and
`unnecessary_abstention` in the review worksheet. Track unsupported assertions
and unnecessary abstentions separately. Do not report a single accuracy figure
from completion counts or count a runtime failure as an appropriate "I don't know".

Focused runs can use repeatable `--case <id>` and `--scenario <id>` arguments.
A selection runs only the selected standalone cases and/or conversations.
Use `--check-only` with the same arguments to validate a selection without
calling the model. An unrecognized id fails rather than silently running zero
questions. Regular batch mode is unaffected.
