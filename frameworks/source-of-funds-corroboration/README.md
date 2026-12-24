# Source-of-Funds Corroboration Framework

A runnable, deterministic engine that tests a customer's declared source of
digital-asset funds against on-chain evidence for the wallets they declare. It
reports, claim by claim, how well the evidence supports the declaration, and sorts it
for a human reviewer. It never sends a declaration the evidence contradicts or fails
to support to the lowest-scrutiny route.

> **In plain terms:** A customer tells the bank where their crypto came from and
> which wallets are theirs. This engine checks the story against the wallets: is
> control of each wallet proven, did the wallets exist when the money is said to have
> arrived, did money of that size come from the kind of counterparty that source
> would use, and does a material share trace to sanctioned, mixer, darknet or scam
> activity. It then puts the declaration in one of three queues and writes the
> reasons. It never accepts or refuses a customer. On 6,000 synthetic customers built
> from a simulated ground truth and deliberately faulty wallet data, none of the
> 1,353 planted declarations that the data contradicted or failed to support got the
> light-touch queue. The limit matters as much as the result: a made-up story written
> to match the wallets passes as easily as a true one (242 of 686 did, about the same
> rate as honest customers), because nothing on-chain can tell them apart. Documents and
> third-party confirmation are what catch those.

---

<!-- STANDALONE-BRIEF -->
> **This page is written to be read on its own.** You do not need to browse the rest of
> the repository to judge what is here. Links out are optional background, never a
> prerequisite.

|  |  |
|---|---|
| **Who this is for** | KYC, onboarding and enhanced-due-diligence analysts assessing customers with digital-asset wealth. |
| **The question it answers** | Does the on-chain evidence for the wallets a customer declared support the source of funds they declared, claim by claim? |
| **What it is** | A small, transparent, runnable scoring engine. Every rule, weight, and threshold is written out in [`METHODOLOGY.md`](METHODOLOGY.md) — there is no black box. It is a reference implementation chosen for auditability, **not a production control**. |
| **What it never does** | It never accepts or refuses a customer, and it never treats a story that matches the wallets as verified. Unknown or missing evidence goes to a person, never to the lowest-scrutiny route. |
| **The data** | 100% synthetic. Every person, entity, and account is fictional — the recurring institution is "Harborview Financial Group". No real customer, list entry, or transaction appears anywhere in this repository. |
| **Who decides** | A qualified human, always. Nothing here clears, blocks, freezes, files, designates, or approves on its own. |

### Do not take the numbers on faith — re-derive them

```bash
cd frameworks/source-of-funds-corroboration
python3 run_validation.py --seed 42 --customers 6000 --trials 4
```

Pure Python standard library: nothing to install, no network access, about 12 seconds. It prints
the same figures published on this page. A continuous-integration job re-runs it on every
change, on a machine the author does not control — the
[workflow](../../.github/workflows/validate.yml) is public, and every claim across the
pillar is indexed in [`../EVIDENCE.md`](../EVIDENCE.md).

### How to read "recall 1.0000" on this page

The engine missed **none** of the 1,353 contradicted or unsupported declarations planted in the test population. Read that the way you would read an attribute sample that came back with zero exceptions: you do not conclude the deviation rate is zero — you conclude it is **below 0.22% at 95% confidence**. That exact one-sided bound is published for every engine in [`../EVIDENCE.md`](../EVIDENCE.md), and it tightens only by testing more true cases. It is a property of this synthetic population, not a forecast about live data.

<!-- /STANDALONE-BRIEF -->

## What it produces

Per declaration:

| Output | Values |
|---|---|
| Per-claim tier | `CORROBORATED`, `PARTIALLY_CORROBORATED`, `UNCORROBORATED`, `CONTRADICTED`, each with machine-readable reason codes, the matched amount and the support ratio |
| Coverage ratio | Share of the declared total matched to consistent, attributed inflow in controlled wallets |
| Wallet-control status | `VERIFIED` (signed message or test transfer), `ATTESTED` (exchange statement), `UNVERIFIED` (none), per wallet |
| Hard-risk overlay | `NONE`, `ELEVATED`, `SEVERE` or `UNKNOWN`, from inflow-weighted exposure to sanctioned, mixer, darknet and scam categories |
| Route | `STANDARD_REVIEW`, `REQUEST_INFORMATION` or `ESCALATE`, with route reasons |

`STANDARD_REVIEW` is a conjunction: every wallet has evidence and a control proof,
screening is complete and clean, nothing is contradicted, and every claim is
corroborated. Unknown or missing evidence fails one of those terms and routes to
`REQUEST_INFORMATION`. Malformed input raises `ValueError`. The full contract and the
rules in firing order are in [`METHODOLOGY.md`](METHODOLOGY.md).

## Validation result (seed 42 — see [`evidence/`](evidence/))

6,000 synthetic customers. The generator simulates what really happened to each
customer, builds the declaration from that truth (truthful, exaggerated or
fabricated), and only then derives the wallet evidence through an attribution layer
with injected error. It does not import the engine. The scenario mix is enriched for
testing and is not an estimate of how often customers misstate their funds.

### The safety gate

| Metric | Result |
|---|---|
| Planted declarations the observed evidence contradicts or fails to support | 1,353 |
| Of those, routed `STANDARD_REVIEW` | **0** (421 `REQUEST_INFORMATION`, 932 `ESCALATE`) |
| Miss rate, exact one-sided 95% upper bound | **0.22%** |
| Same gate on evidence with attribution error removed | 0 of 1,409 |
| Stability | 0 of 5,365 across 4 seeds; pooled upper bound 0.056% |

| Plant | Customers | `STANDARD_REVIEW` | `REQUEST_INFORMATION` | `ESCALATE` |
|---|---|---|---|---|
| Wallet holding the value has no control proof | 275 | 0 | 269 | 6 |
| Stated periods end years before any wallet received value | 256 | 0 | 16 | 240 |
| Declared total 3x to 12x everything the wallets received | 280 | 0 | 11 | 269 |
| Declared source shares no counterparty with the real flows | 268 | 0 | 125 | 143 |
| A hard-risk category supplies 45% to 95% of the value, detected | 274 | 0 | 0 | 274 |

### What the gate does not cover

**On-chain corroboration cannot detect a fabricated source of funds that is
consistent with the on-chain evidence.** These declarations are measured and
deliberately not gated at zero.

| Fabrication | Customers | Reached `STANDARD_REVIEW` | Control that would detect it |
|---|---|---|---|
| Funds layered to arrive through the counterparties the declared source uses | 400 | 152 (38.0%) | Independent documents for the source; transaction-pattern monitoring |
| Wallets really controlled, flows match, beneficial owner is someone else | 198 | 59 (29.8%) | Beneficial-ownership enquiry; third-party confirmation |
| Wallet not controlled, presented with a forged or borrowed exchange statement | 32 | 17 (53.1%) | Signed message or test transfer; statement confirmed with the issuing exchange |
| Hard-risk exposure missed, or the funded wallets not screened | 50 | 14 (28.0%) | A second attribution source; re-screening as labels mature |
| Inconsistent counterparties mislabelled into the declared story | 6 | 0 (0.0%) | A second attribution source; documents for the source |
| **All** | **686** | **242 (35.3%)** | |

Truthful declarations reached `STANDARD_REVIEW` at 33.4%. The fabricated ones are
routed like truthful ones because, on every field the engine reads, they are
truthful. `STANDARD_REVIEW` means the evidence does not contradict the story. It
does not mean the story is true.

### What it costs truthful customers

| Truthful declarations | Reached `STANDARD_REVIEW` | Held (`REQUEST_INFORMATION` or `ESCALATE`) |
|---|---|---|
| All | 1,219 of 3,647 | 66.6% |
| `individual` | 602 of 1,445 | 58.3% |
| `vasp_or_otc_desk` | 142 of 423 | 66.4% |
| `corporate_treasury` | 163 of 584 | 72.1% |
| `early_adopter_or_miner` | 169 of 635 | 73.4% |
| `fund` | 143 of 560 | 74.5% |
| All, scored on error-free evidence | 66.4% of 3,647 | 33.6% |

About half the burden is the assumed attribution error (unattributed counterparties,
wrong labels, missing exports). The rest is the design: unproven wallets, sources
that need a document, real exposure, honest recall error. By largest declared
source the held share runs from 48.3% (`employment_income_via_exchange`) to 97.1%
(`inheritance_or_gift`, which the ledger can barely support). 5.3% of truthful
declarations were escalated.

### Against a coverage ratio alone

| Policy (`STANDARD_REVIEW` when coverage ≥ 0.80) | Positives missed | Truthful at `STANDARD_REVIEW` | Fabricated-but-consistent at `STANDARD_REVIEW` |
|---|---|---|---|
| The engine | 0 of 1,353 | 33.4% | 35.3% |
| Raw coverage: all inflow to declared wallets over the declared total | 988 of 1,353 (73.0%) | 92.5% | 91.2% |
| Matched coverage: the engine's coverage ratio with no other check | 137 of 1,353 (10.1%) | 48.3% | 49.9% |

The engine misses fewer and holds more truthful customers. That is a trade, not a
free gain. All 137 matched-coverage misses are hard-risk plants: funds that arrive
through the expected counterparties and trace to a hard-risk category behind them.

### Where the gate breaks

One dial moved at a time on the same population: `period_grace_years` at 3 lets 6
positives through and at 5 lets 23 through; every hard-risk threshold raised to at
least 0.30 lets 3 through and to at least 0.50 lets 41. `corroboration_floor` from 0.50 to 0.95 and
`amount_contradiction_multiple` from 1.25 to 12 leave the gate at zero and move only
the burden and the escalation count. Full sweep: section 5 of
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md).

## What corroboration looks like, and what it can hide

### By declared source

| Declared source | Corroborating evidence the engine credits | What on-chain evidence cannot establish | Typology the same pattern can hide |
|---|---|---|---|
| Employment income paid or converted through an exchange | Attributed exchange inflow in the stated years | Who funded the exchange account | Third-party deposits shaped like salary; an exchange account used as a pass-through |
| Business proceeds | Payment-processor, exchange or OTC-desk inflow | That the turnover is real trade | Front-company revenue; illicit takings commingled with genuine sales |
| Mining or validator rewards | Mining-pool or staking-validator payouts | Who owned the hardware or the stake | Payouts routed for someone else; purchased "clean" coin presented as mined |
| Token allocation or vesting | Inflow from the token issuer | Why the issuer paid | Undisclosed insider or promoter allocations; proceeds of a manipulated token |
| Trading gains | Exchange, DeFi-protocol or OTC-desk inflow | That gains, not principal from elsewhere, were withdrawn | **Layering**: funds cycled through venues arrive looking like trading withdrawals; wash trading |
| Inheritance or gift | Private-wallet inflow, plus a document | Almost everything: a private-wallet label says nothing about the sender | Third-party funding; informal value transfer; structuring across personal wallets |
| DeFi yield | DeFi-protocol or staking-validator inflow | Origin of the principal that earned the yield | Exploit proceeds; chain-hopping and recursive lending used to obscure origin |
| Sale of an asset | Exchange or OTC-desk inflow, plus a document | That the asset existed and was the customer's to sell | Sale of illicitly obtained assets; wash sales at an inflated price |
| Investor capital | Exchange, OTC-desk or private-wallet inflow, plus a document | Who the investors are | Unregistered pooled investment; payments to earlier investors from later ones; nominee investors |

Unattributed inflow corroborates nothing. It is reported beside a shortfall as a
possible explanation for the reviewer to pursue.

### By customer type

| Customer type | What good corroboration looks like | How the engine treats it | Typology to keep in mind |
|---|---|---|---|
| `individual` | A signed message or test transfer per wallet; exchange and protocol inflow matching income, trading or yield claims | `investor_capital` is atypical and capped at `PARTIALLY_CORROBORATED` | A wallet operated on behalf of someone else |
| `early_adopter_or_miner` | Wallets first seen years ago; pool payouts in the mining years | Same rules; old flows are the least well attributed, so honest claims are held more often | An early-adopter story covering coins acquired later; legacy exposure to early darknet markets |
| `fund` | Investor-capital documents; venue inflow matching trading claims | Employment and inheritance are atypical | Undisclosed investors; commingled third-party money |
| `corporate_treasury` | Processor and OTC inflow matching proceeds; asset-sale documents | Employment and inheritance are atypical | Front-company turnover; round-tripping |
| `vasp_or_otc_desk` | A document for every claim, since wallets carry commingled client flow | Every claim is capped at `PARTIALLY_CORROBORATED` without a document | Client funds presented as proprietary; a nested service behind the customer |

## Run it

```bash
python3 generate_synthetic_data.py --seed 42 --customers 6000
python3 run_validation.py          --seed 42 --customers 6000 --trials 4
```

`run_validation.py` regenerates the population in memory, scores it through the same
CSV-row loader a deployment would use, and writes the evidence pack. It **exits
non-zero** and writes nothing if any of four gates is breached:

| Gate | Fails when |
|---|---|
| Safety | Any planted contradicted-or-unsupported declaration receives `STANDARD_REVIEW`, on the registered seed or any trial seed |
| Error-free | Any planted on-chain contradiction receives `STANDARD_REVIEW` when scored on evidence with attribution error removed |
| Boundary | Directly constructed missing or unknown evidence reaches `STANDARD_REVIEW`, or a malformed input or configuration does not raise `ValueError` |
| Integrity | Engine and generator taxonomies differ, or the engine credits a counterparty the generator's sources never pay through |

The fabricated-but-consistent class is deliberately not gated: a zero there could
only be achieved by building the test population around the engine.

Optional: `--trials N` (the registered seed and the N - 1 seeds after it, default
4), `--customers N`,
`--out DIR`, `--no-write`.

Ad-hoc: `python3 scorer.py` scores [`reference-data/`](reference-data/) and prints
the written basis for one declaration per route. `python3 scorer.py DIR` does the
same for any directory holding `declarations.csv`, `wallets.csv` and `inflows.csv`.

## Files

| File | What |
|---|---|
| [`METHODOLOGY.md`](METHODOLOGY.md) | The regulator-facing spec: contract, rules in firing order, what it cannot detect, validation design, governance. |
| [`scorer.py`](scorer.py) | The deterministic corroboration engine, the reason-code table and the CSV loader. |
| [`generate_synthetic_data.py`](generate_synthetic_data.py) | Latent-truth population: real provenance, declaration scenario, attribution layer with injected error, ground truth. Imports nothing from the engine. |
| [`run_validation.py`](run_validation.py) | Validation harness and evidence: four gates, the undetectable-class measurement, burden tables, sweep, baselines, multi-seed stability. |
| [`reference-data/`](reference-data/) | A 150-customer sample of the engine's input, generated by the same generator. |
| [`tuning.md`](tuning.md) · [`DEPLOYMENT.md`](DEPLOYMENT.md) · [`evidence/`](evidence/) | Recalibration · Copilot mapping · committed run output. |

## Standing caveat

A transparent **reference implementation** for auditability, not a production
control. On-chain corroboration is one input to source-of-funds work: it can
contradict a declaration and it can fail to support one, and it cannot confirm one.
In production the inflow labels and exposure shares come from a chain-analytics
provider whose attribution accuracy must be validated alongside this engine; the
validation report shows what assumed error rates cost. The expectation table, the
document rules and every threshold are illustrative and configurable. The design
draws on public guidance in general terms (FATF on a risk-based approach to virtual
assets, and Wolfsberg Group publications on source of wealth and source of funds)
and quotes none of it. All data is synthetic; Harborview Financial Group and Meridian
Digital Exchange are fictional, and nothing here assesses a real customer or wallet.
