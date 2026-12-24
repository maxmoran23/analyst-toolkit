# Red-Flag Inventory

A deterministic engine that keeps a red-flag inventory honest as new publications
arrive. It verifies that every extracted red flag is quoted verbatim from its source,
reconciles it against the inventory (duplicate, variant of an existing entry, new, or
unsure), and proposes changes with the reasoning attached. It changes nothing until a
named reviewer approves, and it logs every run in a hash-chained record. A second mode
applies the same reconciliation to regulatory-development items so that a recurring
horizon scan reports only what changed.

> **In plain terms:** A team reads advisories, guidance and typology reports and keeps
> a list of the warning signs they describe. Someone, or a model, pulls candidate
> warning signs out of each new publication. This engine checks three things before
> any of them reaches the list. Is the quoted sentence really in the document? Is this
> warning sign already on the list, perhaps in different words? And who approved the
> change? It will send a near-identical sentence to a reviewer before it will merge two
> warning signs that differ by one word, because "above the threshold" and "below the
> threshold" are different red flags. It never edits the list itself.

---

<!-- STANDALONE-BRIEF -->
> **This page is written to be read on its own.** You do not need to browse the rest of
> the repository to judge what is here. Links out are optional background, never a
> prerequisite.

|  |  |
|---|---|
| **Who this is for** | Financial-crime typology and red-flag inventory owners, transaction-monitoring coverage teams, and regulatory-change teams that run a recurring horizon scan. |
| **The question it answers** | Is this extracted red flag really in the source, is it already in our inventory, and who approved the change? |
| **What it is** | A small, transparent, runnable quote-verification, reconciliation, and change-tracking engine. Every rule, weight, and threshold is written out in [`METHODOLOGY.md`](METHODOLOGY.md) — there is no black box. It is a reference implementation chosen for auditability, **not a production control**. |
| **What it never does** | It never merges a red flag into an existing entry on similarity alone: one changed word, number or direction routes to review, and a false merge is a hard build gate. It never changes the inventory without an approval record from a named reviewer, and it never accepts a quote that is not verbatim in the source text supplied. |
| **The data** | 100% synthetic. Every person, entity, and account is fictional — the recurring institution is "Harborview Financial Group". No real customer, list entry, or transaction appears anywhere in this repository. |
| **Who decides** | A qualified human, always. Nothing here clears, blocks, freezes, files, designates, or approves on its own. |

### Do not take the numbers on faith — re-derive them

```bash
cd frameworks/red-flag-inventory
python3 run_validation.py --seed 42 --entries 600 --candidates 3600 --matters 800 --trials 3
```

Pure Python standard library: nothing to install, no network access, about 6 seconds. It prints
the same figures published on this page. A continuous-integration job re-runs it on every
change, on a machine the author does not control — the
[workflow](../../.github/workflows/validate.yml) is public, and every claim across the
pillar is indexed in [`../EVIDENCE.md`](../EVIDENCE.md).

### How to read "recall 1.0000" on this page

The engine missed **none** of the 2,174 candidate red flags whose latent concept is not in the inventory (each must stay out of every existing entry) planted in the test population. Read that the way you would read an attribute sample that came back with zero exceptions: you do not conclude the deviation rate is zero — you conclude it is **below 0.14% at 95% confidence**. That exact one-sided bound is published for every engine in [`../EVIDENCE.md`](../EVIDENCE.md), and it tightens only by testing more true cases. It is a property of this synthetic population, not a forecast about live data.

<!-- /STANDALONE-BRIEF -->

## What it produces

For each intake of candidates, a run record of **proposals**:

| Classification | Meaning | What an approval does |
|---|---|---|
| `REJECTED_QUOTE` | The quote is not a verbatim, contiguous extract of the source text supplied. | Nothing. It is not a proposal. |
| `DUPLICATE` | This source and this quote are already recorded on an entry. | Nothing. No action is needed. |
| `VARIANT` | Same canonical form as a recorded wording of exactly one entry: the same terms and numbers in the same order. | `ACCEPT` attaches the new source and quote to that entry. |
| `REVIEW` | Similar to an entry, not the same form. The proposal names the closest entry and lists the terms and numbers that differ. | The reviewer must choose `ATTACH`, `CREATE` or `REJECT`. `ACCEPT` is refused. |
| `NEW` | No entry is close. | `ACCEPT` creates an entry. |

Each proposal carries the quote, its SHA-256, the matched entry, the similarity score,
the shared and unmatched terms on each side, whether the numbers and the word order
agree, and reason codes. A candidate that is already open from an earlier run, already
decided, or repeated within the intake is counted as `SUPPRESSED` and is not proposed
again. Alongside the proposals: an append-only run log, and in horizon
mode a per-scan report of `NEW`, `UPDATED`, `REVIEW` and carried-forward `UNCHANGED` /
`NOT_SEEN` matters.

## Validation result (seed 42, 600 inventory entries, 3,600 candidates, 800 regulatory matters — see [`evidence/`](evidence/))

| Metric | Result |
|---|---|
| False merges (a new red flag merged into an existing entry) | **0 of 2,174**. Exact one-sided 95% upper bound 0.1377%. Pooled over 3 seeds: 0 of 6,531, bound 0.0459% |
| Known red flags merged into the wrong entry | **0 of 499** merges |
| Unverifiable quotes accepted (altered, word dropped, stitched, paraphrased, absent) | **0 of 270** |
| Genuine verbatim quotes rejected | 0 of 3,330 |
| Inventory changed without an approval record | **never**: byte-identical after reconciliation, in memory and on file |
| Same intake reconciled a second time | **0 new proposals** (first run: 3,023) |
| Malformed, unnamed, stale or unsupported approvals applied | 0 of 13 attempts |
| Re-extractions of a recorded source recognised as `DUPLICATE` | 295 of 295 |
| True variants merged automatically | 204 of 861 (23.7%) |
| True variants sent to `REVIEW` (reviewer workload) | 530 (61.6%); the right entry is named in 89.2% |
| True variants proposed as `NEW` (inventory bloat if accepted unread) | 127 (14.8%) |
| New red flags sent to `REVIEW` instead of `NEW` (reviewer workload) | 1,647 of 2,174 (75.8%) |
| Naive baseline: exact match on the normalized string | merges 458 known red flags (engine 499); proposes 698 known red flags as new entries (engine 127); accepts 270 unverifiable quotes (engine 0) |
| Looser merge rules on the same proposals | same terms in any order: 132 false merges; similarity score of 0.80 or more: 926 false merges |
| Horizon: materially changed item reported `UNCHANGED` | **0 of 675**. 95% upper bound 0.4428% |
| Horizon: item linked to a different matter | 0 of 1,193 linked items |
| Horizon: unchanged items carried forward without a report | 487 of 522 |

Stable across seeds 42, 43, 44: zero false merges, zero accepted unverifiable quotes and zero silent
regulatory changes on every seed. Automatic-merge rate 23.7% to 25.2%.

The ground truth is a latent concept held by the generator, not the engine's own rule,
and the generator does not import the engine. Both points are explained in
[`METHODOLOGY.md`](METHODOLOGY.md) section 7. The low automatic-merge rate is the price
of the zero: the sweep in
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md) section 5 shows that
every looser rule tested merges different red flags.

## Record formats

**Inventory** (`red-flag-inventory/1`). One entry per red flag; every entry cites at
least one source with the verbatim quote.

```json
{
  "schema": "red-flag-inventory/1",
  "institution": "Harborview Financial Group",
  "version": 1,
  "entries": [
    {
      "flag_id": "RF-000023",
      "statement": "At values kept above the declaration threshold, a commercial account holder purchases high-value luxury goods.",
      "typology": "Corruption and politically exposed persons",
      "status": "ACTIVE",
      "origin": {"kind": "seed"},
      "sources": [
        {
          "source_id": "PUB-DFCU-2026-005",
          "issuer": "Dravellia Financial Crimes Unit",
          "title": "Supervisory Bulletin 2026-10: corruption and politically exposed persons",
          "published": "2026-05-05",
          "quote": "At values kept above the declaration threshold, a commercial account holder purchases high-value luxury goods."
        }
      ]
    }
  ]
}
```

**Candidate.** One extracted red flag with the quote and the source text it was taken
from. `source_text` is the passage, page or document the extractor read. The engine
hashes it and records the hash; it does not store the text.

```json
{
  "candidate_id": "CAND-000031",
  "source": {
    "source_id": "PUB-NFIU-2025-012",
    "issuer": "Norvenia Financial Intelligence Unit",
    "title": "Guidance Note 2025-03: corruption and politically exposed persons",
    "published": "2025-06-07"
  },
  "typology": "Corruption and politically exposed persons",
  "quote": "At values kept beneath the declaration threshold, a commercial account holder purchases high-value luxury goods.",
  "source_text": "... the passage the quote was lifted from ..."
}
```

**Approval record.** The only input that can change an inventory. It is bound to one
run and to the SHA-256 of the inventory the proposals were made against. A blank or
placeholder reviewer (`system`, `auto`, `bot`, `n/a` and similar) is refused.

```json
{
  "approval_id": "APR-2026-0007",
  "reviewer": "Ines Valcourt",
  "decided": "2026-03-04",
  "run_id": "RUN-c38c8e323f2dbf8d",
  "inventory_sha256": "6b0657e9a452e19c3e1621d88fe4daaca5dea67ffd5c826d1bc7d58bbe016d41",
  "decisions": [
    {"proposal_id": "P-c32da4a1fba9f5ae", "decision": "ACCEPT"},
    {"proposal_id": "P-8fcc3b45d1966c8c", "decision": "CREATE",
     "note": "Below-threshold purchasing is a different red flag from RF-000023."},
    {"proposal_id": "P-d4e97605db8e36b6", "decision": "REJECT",
     "note": "Out of scope for this inventory."}
  ]
}
```

| Decision | Effect |
|---|---|
| `ACCEPT` | Take the engine's proposal: attach for `VARIANT`, create for `NEW`. Refused for `REVIEW`. |
| `ATTACH` + `flag_id` | Attach the source and quote to the named existing entry. |
| `CREATE` | Create a new entry from the quote. |
| `REJECT` | Record the decision. Change nothing. The same extraction is not proposed again. |

**Horizon item** (second mode): `item_id`, `authority`, `jurisdiction`,
`development_type` (`RULEMAKING`, `LEGISLATION`, `ENFORCEMENT`, `GUIDANCE`,
`CONSULTATION`, `POLICY_STATEMENT`, `DEADLINE`), `reference`, `title`, `summary`,
`stage`, `key_date`.

## Worked example

The committed sample in [`reference-data/`](reference-data/) holds 24 inventory entries
and 40 candidates. Two of the candidates come from the same fictional publication and
differ by one word.

**1. Reconcile.** The inventory file is opened read-only.

```bash
cd frameworks/red-flag-inventory
mkdir -p /tmp/rfi
python3 engine.py reconcile --inventory reference-data/inventory.json \
    --candidates reference-data/candidates.json \
    --log /tmp/rfi/run-log.jsonl --out /tmp/rfi/proposals.json --label "March intake"
```

```
RUN-c38c8e323f2dbf8d  {"NEW": 13, "REJECTED_QUOTE": 6, "REVIEW": 19, "SUPPRESSED": 1, "VARIANT": 1}  new proposals: 33
```

Three of the results:

| Candidate | Quote | Result | Why |
|---|---|---|---|
| `CAND-000012` | "At values kept **above** the declaration threshold, a commercial account holder purchases high-value luxury goods." | `VARIANT` of `RF-000023` | `SAME_CANONICAL_FORM`: the wording equals the entry's, from a publication not yet cited on it. |
| `CAND-000031` | "At values kept **beneath** the declaration threshold, a commercial account holder purchases high-value luxury goods." | `REVIEW`, closest entry `RF-000023` | `UNMATCHED_TERMS`: score 0.8559, candidate-only term `below`, entry-only term `abov`. Eleven shared terms and one decisive difference. |
| `CAND-000011` | "A new customer closes a number of accounts in under 1 year, without accounting for the origin of the wealth." | `REJECTED_QUOTE` | `QUOTE_NOT_FOUND`: the sentence does not appear in the source text supplied with it. |

A matcher that merged on similarity alone would have attached `CAND-000031` to
`RF-000023` at a score of 0.86.

**2. Reconcile the same intake again.** Nothing new is proposed.

```
RUN-2cc2e82219bd83f7  {"REJECTED_QUOTE": 6, "SUPPRESSED": 34}  new proposals: 0
```

**3. Approve.** Save the approval record shown above as `/tmp/rfi/approval.json` and
apply it. Writing to `--out` leaves the original inventory file untouched; without
`--out` the inventory file is replaced.

```bash
python3 engine.py apply --inventory reference-data/inventory.json \
    --proposals /tmp/rfi/proposals.json --approval /tmp/rfi/approval.json \
    --log /tmp/rfi/run-log.jsonl --out /tmp/rfi/inventory-v2.json
python3 engine.py verify-log --log /tmp/rfi/run-log.jsonl
```

```
applied APR-2026-0007 by Ines Valcourt: 3 decisions, inventory version 2
run log chain: VERIFIED
```

`RF-000023` now carries a second source stamped with the approval, the reviewer, the
run and the proposal. `RF-000025` exists, created from the "beneath" quote. The run log
holds three chained entries: the two reconciliations and the approval, with the
inventory hash before and after.

**4. Horizon mode.** Three dated scans against one log:

```bash
for d in 2026-03-02 2026-04-09 2026-05-16; do
  python3 engine.py horizon --log /tmp/rfi/horizon-log.json \
      --items reference-data/horizon-scans.json --scan-date $d --out /tmp/rfi/horizon-$d.json
done
```

```
2026-03-02  {"NEW": 10, "NOT_SEEN": 0, "REVIEW": 0, "UNCHANGED": 0, "UPDATED": 0}
2026-04-09  {"NEW": 1, "NOT_SEEN": 4, "REVIEW": 3, "UNCHANGED": 1, "UPDATED": 5}
2026-05-16  {"NEW": 1, "NOT_SEEN": 5, "REVIEW": 1, "UNCHANGED": 3, "UPDATED": 6}
```

Each report lists only the items that are not `UNCHANGED`, with the fields that changed
and the class of text change.

## Run it

```bash
python3 generate_synthetic_data.py --seed 42 --entries 600 --candidates 3600 --matters 800
python3 run_validation.py          --seed 42 --entries 600 --candidates 3600 --matters 800 --trials 3
```

`run_validation.py` builds the population, runs both modes, writes the evidence pack
and **exits non-zero if any candidate with a new latent concept is merged, any
unverifiable quote is accepted, the inventory changes without an approval, a repeated
intake produces a proposal, a malformed approval is applied, the log fails to verify,
or a materially changed regulatory item is reported `UNCHANGED`**. Options: `--no-write`
runs every gate and writes nothing; `--out DIR` redirects the evidence;
`--negative-control` runs the same harness with a similarity-only matcher and must
exit non-zero.

From Python:

```python
import engine as E

run = E.reconcile(inventory, candidates, prior_log=log_entries)   # proposals only
updated, log_payload = E.apply_approval(inventory, run, approval) # returns a new inventory
report, horizon_log = E.horizon_scan(prior_horizon_log, items, "2026-04-09")
```

## Files

| File | What |
|---|---|
| [`METHODOLOGY.md`](METHODOLOGY.md) | The specification: quote verification, the merge rule, approval, the run log, horizon mode, the validation design and its limits. |
| [`engine.py`](engine.py) | The engine and its command line (`reconcile`, `apply`, `horizon`, `verify-log`). Standard library only. |
| [`generate_synthetic_data.py`](generate_synthetic_data.py) | Seeded population built from a latent concept catalog and an independent paraphrase layer. Does not import the engine. |
| [`run_validation.py`](run_validation.py) | The validation harness, the gates and the evidence writer. |
| [`tuning.md`](tuning.md) · [`DEPLOYMENT.md`](DEPLOYMENT.md) | Calibration against a team's own labelled pairs · deployment mapping. |
| [`evidence/`](evidence/) | Committed run output: report, metrics, sweep, confusion matrix, manifest and sample proposals. |
| [`reference-data/`](reference-data/) | A small committed sample of the generator's output. |

## Standing caveat

A transparent **reference design**, not a production control. All validation data is
synthetic: the issuers, publications, quotes and regulatory items are invented, and the
sentences come from a slot grammar far more regular than real advisories. In practice a
team would feed it candidates extracted from the public material it already reads,
such as financial intelligence unit advisories, supervisory guidance and typology
reports. No such text is in this repository. The engine does not extract candidates and
does not judge whether a red flag is correct or relevant. It verifies that a quote
is in the text supplied, decides whether two wordings have the same canonical form, and
records who approved what. The merge rule rests on a hand-built English lexicon that
must be re-validated on a team's own labelled pairs before reliance; see
[`tuning.md`](tuning.md). The approval check records a named reviewer and does not
authenticate that person.
