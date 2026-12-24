# Reference data — source-of-funds corroboration

A small, committed sample of the synthetic input this framework's engine consumes.
It holds 150 customers versus the 6,000 used for validation (2.5%). The full validation population is regenerated from seed into `data/`
(gitignored by design — credibility is reproduction-from-seed, not data-in-repo);
this pack exists so the framework folder is fully self-contained for a reader
browsing it on its own.

> **In plain terms:** Four small spreadsheets of made-up customers: what each one
> declared about where their crypto came from, the wallets they listed, what those
> wallets received, and a separate answer key saying what really happened. The
> engine reads the first three. The answer key is for checking it and is never
> shown to it.

`python3 scorer.py` (run from the framework folder) scores this pack and prints the
written basis for one declaration per route.

## `declarations.csv` — 222 rows (validation scale: 9,370)

One row per declared source. A customer has one to three rows.

| Column | Meaning |
|---|---|
| `customer_id` | Unique customer identifier (synthetic). |
| `customer_type` | `individual`, `early_adopter_or_miner`, `fund`, `corporate_treasury` or `vasp_or_otc_desk`. |
| `claim_id` | Unique claim identifier. |
| `source_category` | Declared source: one of the nine registered categories (for example `trading_gains`, `mining_or_validator_rewards`, `inheritance_or_gift`). |
| `claimed_amount_usd` | Value the customer says reached the declared wallets from this source. |
| `period_start_year`, `period_end_year` | Inclusive calendar years the source is said to have funded the wallets. |
| `document_supplied` | 1 if a supporting document was supplied. Recorded, not verified. |

## `wallets.csv` — 301 rows (validation scale: 11,537)

One row per declared wallet. A customer declares one to four.

| Column | Meaning |
|---|---|
| `customer_id` | The declaring customer. |
| `wallet_id` | Unique wallet identifier (synthetic — not a real chain address). |
| `control_proof` | How control was evidenced: `signed_message`, `test_transfer`, `exchange_statement` or `none`. |
| `evidence_available` | 0 when no analytics export exists for the wallet; every evidence column is then blank. |
| `first_seen_date` | ISO date of the wallet's first inbound value. |
| `exposure_sanctioned`, `exposure_mixer`, `exposure_darknet`, `exposure_scam` | Share of the wallet's inflow value traced to each hard-risk category. Blank means not screened, which is not the same as zero. |

## `inflows.csv` — 1,019 rows (validation scale: 43,516)

One row per wallet, calendar year and counterparty category, as the attribution
layer reported it (with injected error).

| Column | Meaning |
|---|---|
| `wallet_id` | The receiving wallet. |
| `year` | Calendar year of the inflow. |
| `counterparty_category` | `exchange`, `otc_desk`, `mining_pool`, `staking_validator`, `token_issuer`, `defi_protocol`, `payment_processor`, `private_wallet` or `unattributed`. |
| `amount_usd` | Value received that year from that counterparty category. |

## `ground_truth.csv` — 150 rows (validation scale: 6,000)

One row per customer. The engine never reads this file.

| Column | Meaning |
|---|---|
| `customer_id`, `customer_type` | The customer. |
| `scenario` | How the declaration was built from the truth: `truthful`, `exaggerated_mild`, `exaggerated_gross`, `source_mismatch`, `timeline_impossible`, `uncontrolled_wallet`, `hard_risk_dominated`, `layered_consistent` or `third_party_front`. |
| `declaration_truth` | `truthful`, `exaggerated` or `fabricated`. |
| `gate_class` | Ground-truth class: `truthful`, `mild_exaggeration`, `contradicted_or_unsupported` (the safety-gate positive class), `consistent_by_construction` or `signal_erased_by_attribution`. |
| `primary_source_category` | The largest declared source. |
| `declared_total_usd`, `true_total_inflow_usd` | What was declared, and what the wallets really received before attribution error. |
| `uncontrolled_wallet_id` | The wallet the customer does not control, where the scenario plants one. |
| `true_hard_risk_category`, `true_hard_risk_share` | The planted hard-risk category and its true share of inflow, where present. |
| `mislabelled_into_story_share` | Share of the mismatched claim that mislabelling moved onto counterparties the declared source would use. |
| `attribution_errors` | Errors the attribution layer applied to this customer, separated by `\|`. |

This pack holds 89 truthful, 15 mildly exaggerated, 30 contradicted-or-unsupported
and 16 consistent-by-construction customers. At this size it happens to contain no
`signal_erased_by_attribution` row.

## Regeneration

From the repository root:

```bash
python3 _tooling/build_reference_data.py --only source-of-funds-corroboration
```

The build is deterministic (seed 42): every run reproduces these files
byte-identically, and the `reference-data` CI job re-derives and diffs them on
every change, so this pack can never silently drift from the generator.

All records are seeded synthetic data produced by this framework's own
`generate_synthetic_data.py`. No real person, entity, account, or event is
represented; any resemblance to a real name is coincidental by construction.

**Confidence: HIGH — generated by the same seeded generator as the validation population and byte-verified by the `reference-data` CI job on every change.**
