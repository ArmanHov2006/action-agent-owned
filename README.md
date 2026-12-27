# action-agent-owned

This repo has three parts:

- a small tool-calling agent,
- a separate judge that checks a run's collected rows in three layers,
- functions in `judge.py` that compare two judge models' verdicts (agreement rate, and Cohen's kappa with a bootstrap interval). They have no command-line entry point. Only the tests call them, with the LLM call mocked.

The agent and the judge are not connected yet. The agent loop returns `"collected": []`, and `main.py` never calls the judge. The judge is tested on fixture runs in `judge.py` and the test files.

The judge design comes from problems seen in an earlier project, judge-reliability. Commit messages here use that project's rubric version labels (r6, r9).

---

## The problem behind the judge design

In judge-reliability, a saved LLM judge verdict failed a product with 18.2K reviews against a goal of at least 200 reviews. Its reason says the product "only has 18.2K reviews" (`judgments.jsonl`, line 451, in that repo).

Comparing 18.2K with 200 is simple arithmetic. That judge asked a language model to do it.

Commit `c40c712` here builds a similar fixture in `judge.py` (18.2K reviews against a goal of at least 200), with a prompt that tells the model to re-check the numbers. No model output is saved in this repo. That failure led to the layered judge below.

---

## Design decisions

### Python checks the numbers, the LLM checks the rest

The judge runs in layers. A Python gate checks the number limits first. If it fails, the judge returns at once and makes no LLM call. Only if it passes does the model run.

The model gets the goal text and only the `source_url` of the winning row (a whitelist, `JUDGMENT_FIELDS`). The collected `review_count` and `rating` are left out, so the model has no collected numbers to compare with the limits. The goal text, which holds the limit numbers, still reaches the model. The run passes only if the gate passed and the model returns `pass: true`.

The layer 2 prompt (`JUDGE_SYSTEM_PROMPT_R9` in `judge.py`) tells the model not to re-check numbers. The notes for commit `93b65e2` say that prompt alone was not enough, so the collected numbers are also removed from what the model sees.

### Provenance is layer 0

A row is kept only if the fetched page gives the same `review_count` and `rating`, each next to its own label, and its site matches the fetched page's site. Rows that fail are dropped one by one. If no row survives, the run fails before the numeric gate and before any LLM call.

Four details, each covered by a test:

- **The page text comes only from `role:"tool"` messages**, the text a tool actually fetched. Assistant messages are left out, so a number the model invents cannot match its own claim.
- **Digit-boundary matching.** A plain substring check matched `50` inside `150`. Now a number must not have another digit right before or after it. The failing test (`efdf108`) was committed before the fix (`34eabec`).
- **A number must stand next to its label.** Digit boundaries were not enough: a made-up row with 289 reviews and a rating of 5 passed on a page where 289 was the price and 5 was the end of "out of 5 stars". Now a review count must come right before "ratings" or "reviews", and a rating right before "out of 5" or "/5". Prices and dates are taken out first, so the 4/5 in `4/5/2026` is not a rating. Values are compared as numbers, so `18200` matches `18.2K`.
- **Same-domain check.** A row survives only if its `source_url` host matches the fetched page's host. Otherwise correct numbers credited to the wrong site would pass.

### Rows are judged whole, and empty limits fail closed

Field extraction first merged every row into one dictionary, where the last row won. A weaker later row (an accessory with 50 reviews) overwrote the real product's 18.2K and failed the gate on the wrong row.

Now each row is judged whole. The gate passes if any single row meets every limit on its own, and only that row's `source_url` reaches the LLM layer.

A goal with no limits the parser can read fails closed. An empty set of limits is treated as a parsing failure, not a pass. Limits with a comma or a K are read in full: `1,000 reviews` used to be read as 0, which let every product through.

### The regression gate exits non-zero

`scorer_run(dataset, baseline)` runs the full judge over a labeled dataset, counts the runs where the verdict equals the expected label, and calls `sys.exit(1)` when that count is below `baseline`. The baseline is passed in as a parameter, which keeps the function easy to test. Only `test_scorer.py` calls it; there is no command-line entry point.

### Cohen's kappa, not only the agreement rate

Two judges agree by chance some of the time, so the raw agreement rate overstates how well they agree. Kappa subtracts that chance agreement.

Two judges that pass everything agree 100% of the time. In that case kappa is undefined (see below), so the report does not show it as strong agreement.

`p_e` (chance agreement) is computed from each judge's own pass and fail rates, not by assuming they are equal.

Agreement only tells you something on runs that reach the LLM. Both judges run the same Python layers, so runs stopped at layer 0 or layer 1 always agree. The test dataset is built so its runs reach layer 2.

### Undefined kappa is a branch, not an exception

When every judgment falls in one class, `p_e == 1` and kappa is undefined. `cohen_kappa` returns `nan` rather than `1.0`, and `kappa_bootstrap_ci` raises `ValueError` when every resample is undefined.

The report checks `math.isnan` before calling the bootstrap and prints `undefined` with the reason. Without this check, a single-class input would make the bootstrap raise.

### The bootstrap seed is fixed in the report

`reliability_report` fixes the seed at 10, so the same input gives the same interval each run and a changed report means changed input. The report does not take a seed or a resample count. `kappa_bootstrap_ci` itself accepts both (`n` defaults to 10,000).

### Failures are classified before they are retried

In `llm.py`, HTTP 429, any 5xx status, and network errors are retried up to three times, waiting 1, 2 and 4 seconds. Any other error status (for example 401 or 400) raises at once, because retrying cannot help. When retries run out, `ask` raises `RuntimeError`, and the agent loop catches it and stops cleanly instead of running to the step limit.

---

## What the numbers mean

`reliability-report-sample.md` is a **format sample** built from mock verdicts, and the file says so. It shows the shape of the report, not a reliability result.

It reports 75% agreement, kappa 0.53, and a `[0.00, 1.00]` interval. These match the eight mock pairs in the last `__main__` block of `judge.py`. On eight rows the interval spans 0 to 1, which shows the point estimate says almost nothing. That is why the report prints the interval.

---

## Layout

| File | What it holds |
|---|---|
| `main.py` | agent loop: the model picks a tool, the tool runs, the result goes back to the model, until `finish` or 20 steps |
| `llm.py` | OpenAI chat call (`gpt-4o-mini`), tool schemas for `httpGet`, `askUser` and `finish`, error classification, retry with backoff |
| `tools.py` | `httpGet`, `askUser` (`finish` has no function; `main.py` handles it) |
| `judge.py` | provenance filter (layer 0), number gate (layer 1), LLM judgment (layer 2), `judge_reliability`, `reliability_report`, `cohen_kappa`, `kappa_bootstrap_ci` |
| `scorer.py` | `scorer_run`, the regression gate |
| `test_*.py` | 22 pytest test functions; they run offline, with the judge's LLM call mocked rather than the HTTP client |

`package.json` is an unused npm stub and is not part of the project.

## Running it

Needs Python 3.9 or newer. pytest is not in `requirements.txt`, so install it too.

```bash
pip install -r requirements.txt pytest
export OPENAI_API_KEY=...   # or put OPENAI_API_KEY in a .env file
python main.py
python -m pytest
```

`python main.py` runs a demo task. It asks for a GitHub username at the keyboard, fetches that user from `api.github.com`, and prints a step trace and the model's summary. It needs an OpenAI key and does not run the judge.

`python -m pytest` needs no key.

### Small example

`python judge.py` runs the judge's offline fixtures and makes no LLM call:

```
{'pass': True, 'reason': '1 rows grounded in raw text', 'survivors': [{'review_count': '18.2K', 'rating': 4.6, 'source_url': 'amazon.ca/dp/PRODUCT'}]}
['amazon.ca/dp/PRODUCT']
['amazon.ca/dp/PRODUCT', 'amazon.ca/dp/ACCESSORY']
{'pass': False, 'reason': 'all rows hallucinated'}
kappa = 0.53 [0.00, 1.00]
```

The accessory row is dropped because its numbers are not in the page text. The second run fails because none of its numbers are in the page text. It also has no `page_url`, so the site check would drop its rows too.

---

## Known limits

- The agent and the judge are not connected. The agent returns no collected rows and no `page_url`, so the judge would fail every agent run at layer 0.
- Layer 0 checks only `review_count` and `rating`. A row with neither field passes layer 0 if its site matches, and the number gate then rejects it. A row with no `source_url` makes layer 0 raise `KeyError`, unless its numbers are missing from the page text.
- Layer 0 does not know which product a number belongs to. If the page also shows another product's "5.0 out of 5", or one reviewer's, a made-up rating of 5 still passes.
- Labels are matched in plain English text on one line. A page that writes `Reviews: 250`, or splits the number and its label with HTML tags, gets its honest rows dropped. `18 250 reviews`, with a space inside the number, is read as 250.
- Hosts are compared as text, so `www.amazon.ca` and `amazon.ca` count as different sites.
- The goal parser reads numbers written before `reviews`, `ratings`, `stars` or `out of 5`, always as minimums. If it can read one limit but not another (`two hundred reviews and 4 stars`), only the one it read is checked.
- The judge's own LLM call (`judge_runs`) has no retry.
- In `llm.py`, an error response whose body is not JSON raises outside the retry logic, and the agent loop does not catch it.
