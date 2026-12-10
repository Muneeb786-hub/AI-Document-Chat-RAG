# Retrieval and answer evaluation

The versioned synthetic corpus in `backend/evaluation/dataset.json` contains four documents,
seven pages and sixteen questions (twelve development and four acceptance fixtures). Every answerable question has approved answer aliases and
supporting document/page/quote annotations. Five questions require refusal, covering: an absent fact,
a document scope excluding the answer, and an empty selection. Other cases cover numerical facts,
negation, same-named files, multiple documents and an instruction embedded in an untrusted source.
No customer documents or provider credentials are part of the dataset.

## Offline regression gate

From `backend`:

```sh
python -m pytest -q tests
python -m evaluation.run --mode retrieval --output /tmp/retrieval-report.json
```

The default runner creates disposable PDFs, ingests through the real document lifecycle, and uses
SQLite eligibility, lexical demo embeddings, Chroma ranking, the production chunker and snippets.
It redirects both storage paths into a temporary directory before importing application singletons.
It clears the provider key, generates a temporary workspace token and never opens existing user storage.
It writes only metrics and case IDs, not credentials, prompts or answers. No dependencies are added.

Tests require the supporting passage at rank one for every single-fact question, including Lyra,
and within two results for the two-document comparison, using threshold 0.1. The CLI defaults to
top-k 2 and threshold 0.1; use `--top-k` and `--threshold` to compare configurations. These are explicit
benchmark settings, not changes to the application's production defaults. The report records the
ranking version and lexical weight alongside the embedding configuration. Exact query coverage
reranking resolves the previous Lyra/Orion inversion without changing gold answers or cosine scores.
Recall at rank one remains 0.5 for the comparison because one passage cannot cover two documents;
it should not be interpreted as single-answer accuracy. Missing-fact cases may retrieve related text:
retrieval overlap alone does not prove answerability.

Answer-path tests replace only generation with clearly scripted responses. They check that expected
answers and refusals pass through the real pipeline and citations. A separate test verifies that
deleting a persisted document makes both synchronous and streamed queries refuse without calling
a provider. Mutation tests verify that wrong numbers, wrong documents, shifted offsets, fabricated
quotes, extra claims, missing/irrelevant labels and speculative refusals fail evaluation.

These offline results are **not measurements of a live language model's accuracy or instruction
resistance**. The injection case tests evidence selection offline; live generation must be measured
separately. The offline report deliberately omits answer-quality metrics.

## Optional live benchmark

With `OPENAI_API_KEY` explicitly exported in your shell, run:

```sh
python -m evaluation.run --mode live --output /tmp/live-retrieval-report.json
```

This sends only the synthetic corpus/questions to the configured OpenAI embedding and generation
models and incurs provider charges. It uses the existing model configuration and P0 protections;
it never falls back to demo responses. Temporary storage remains isolated. Do not put a key into the
command or commit reports containing private data. Live evaluation is opt-in and is not run by pytest.

The JSON report records dataset version, mode, model identifiers, top-k, threshold, per-case results
and aggregate metrics. Request failures count as failures. The runner exits nonzero if any answerable
case lacks evidence, or any live answer fails the quality checks. This intentionally strict gate
makes regressions visible; there is no success response substituted after provider failure.

## Metric definitions and limits

- **Evidence recall:** proportion of each question's gold claims whose supporting quote is in a
  retrieved chunk from the correct document and page. Only answerable questions enter its mean.
- **Answer accuracy:** every expected claim appears as an approved answer alias, with no extra
  answer units. Case and punctuation are normalized. Each sentence or line is one answer unit.
- **Citation support:** every answer unit has a marker; every marker supports that unit using the
  annotated gold passage; all claims are supported; no unused citations remain. Document scope,
  page, offset basis and exact `page[start:end] == snippet` must also hold. Gold evidence matching
  tolerates whitespace changes caused by PDF wrapping; provenance substring checks do not.
- **Refusal correctness:** missing-evidence cases must return the application's exact canonical
  refusal with no citations or appended guesses. Answerable cases must not refuse.
- **Pass rate:** all applicable checks must pass. Refusal rate uses only unanswerable questions,
  rather than diluting failures across the entire dataset.

This is a small, conservative alias-based benchmark, not a general semantic-entailment judge.
A valid new paraphrase can fail and should receive human review before adding an alias. Expected
answers use one claim per sentence or line, with markers before punctuation. A citation label alone
cannot make a wrong answer pass. Production reference validation remains syntactic; evaluation does
not silently add a semantic guard to runtime answers. Extend this corpus with independently reviewed
questions and a held-out set before claiming broad model quality, multilingual coverage or calibrated
confidence. Increment the dataset version when changing gold facts, aliases or cases.

Version 1.1 reports development and acceptance results separately. The acceptance fixtures are
synthetic authored variations, not independently reviewed or a hidden statistical holdout. Do not
claim independent generalization from this split. Ranking parameters remain unchanged.
