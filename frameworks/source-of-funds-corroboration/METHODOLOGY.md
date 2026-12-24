# Methodology — Source-of-Funds Corroboration Engine

The regulator-facing specification of the corroboration and routing logic. Every
input, table, threshold and rule below exists as a named construct in
[`scorer.py`](scorer.py); that file is the executable form. Evidence:
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md). Shared governance:
[`../GOVERNANCE.md`](../GOVERNANCE.md).

> **In plain terms:** A customer says "my crypto came from mining between 2014 and
> 2017, and from trading since" and lists the wallets they say are theirs. This
> engine checks that story against what the wallets show: can the customer prove
> they control each wallet, did the wallets exist when the story says the money
> arrived, did money of that size arrive from the kind of counterparty that source
> would use, and does a material share trace to sanctioned, mixer, darknet or scam
> activity. It reports how well each claim is supported and sorts the declaration
> into one of three queues for a person. It never accepts or refuses a customer, and
> a story that matches the wallets is not thereby true.

---

## 1. Problem framing and error posture

Public guidance on a risk-based approach to virtual assets (FATF) and on source of
wealth and source of funds (the Wolfsberg Group) describes the same task in general
terms: understand where a customer's funds came from, corroborate the account to a
degree proportionate to the risk, and record the basis. For digital-asset wealth,
part of that corroboration can be done against the public ledger. This engine is
that part and nothing more.

The errors are not symmetric.

| Error | What it is | Posture |
|---|---|---|
| False negative | A declaration the evidence contradicts, or fails to support, reaches the lowest-scrutiny route | Build gate: zero on the planted positive class |
| False positive | A truthful declaration is asked for more information or escalated | Operational cost: measured by customer type and source, not gated |
| Out of reach | A fabricated declaration that matches everything the wallets show is routed like a truthful one | Not detectable here: measured and reported, never gated (section 4) |

Every route ends with a human. The engine decides how much scrutiny a declaration
gets first and writes down why.

## 2. Contract

### 2.1 Inputs

One `Declaration` per customer.

| Record | Field | Type | Meaning |
|---|---|---|---|
| `Declaration` | `customer_id` | string | Non-empty identifier |
| | `customer_type` | registered value | `individual`, `early_adopter_or_miner`, `fund`, `corporate_treasury`, `vasp_or_otc_desk` |
| | `claims` | 1 or more `SourceClaim` | The declared sources |
| | `wallets` | 0 or more `WalletEvidence` | The declared wallets. Empty is valid input and routes to a human |
| `SourceClaim` | `claim_id` | string | Unique within the declaration |
| | `category` | registered value | One of the nine source categories in section 3.2 |
| | `claimed_amount_usd` | number > 0 | Value the customer says reached the declared wallets from this source |
| | `period_start_year`, `period_end_year` | integer years | Inclusive calendar years the source funded the wallets |
| | `document_supplied` | boolean | A supporting document was supplied. Recorded, not read or verified |
| `WalletEvidence` | `wallet_id` | string | Unique within the declaration |
| | `control_proof` | registered value | `signed_message`, `test_transfer`, `exchange_statement`, `none` |
| | `evidence_available` | boolean | False when no analytics export exists for the wallet |
| | `first_seen_date` | ISO date `YYYY-MM-DD` | First inbound value. Required when evidence is available |
| | `inflows` | 0 or more `InflowFact` | Inflow totals by calendar year and counterparty category |
| | `exposure_sanctioned`, `exposure_mixer`, `exposure_darknet`, `exposure_scam` | share in [0, 1], or absent | Share of the wallet's inflow value, direct and indirect, traced to each hard-risk category. Absent means not screened |
| `InflowFact` | `year` | integer year | Calendar year of the inflow |
| | `counterparty_category` | registered value | `exchange`, `otc_desk`, `mining_pool`, `staking_validator`, `token_issuer`, `defi_protocol`, `payment_processor`, `private_wallet`, or `unattributed` |
| | `amount_usd` | number ≥ 0 | Value received that year from that counterparty category |

The share of inflow that is unattributed is not a separate input. It is the
`unattributed` rows, so it cannot disagree with the totals.

A control proof says how the customer evidenced control of the wallet. A signed
message or a test transfer of an agreed amount is cryptographic. An exchange
statement (for example a statement issued by the fictional Meridian Digital Exchange
naming the customer as the account holder) is an attestation by a third party and is
weaker. `load_declarations(directory)` reads the same contract from three CSV files;
[`reference-data/`](reference-data/) holds a sample.

### 2.2 Outputs

One `Assessment` per declaration.

| Field | Values | Meaning |
|---|---|---|
| `route` | `STANDARD_REVIEW`, `REQUEST_INFORMATION`, `ESCALATE` | The queue. `STANDARD_REVIEW` is the lowest-scrutiny route |
| `route_reasons` | reason codes | Why that route, in a fixed order |
| `claims[]` | `ClaimResult` | Per claim: `tier`, `reasons`, `claimed_amount_usd`, `matched_amount_usd`, `support_ratio`, `unattributed_in_period_usd` |
| `claims[].tier` | `CORROBORATED`, `PARTIALLY_CORROBORATED`, `UNCORROBORATED`, `CONTRADICTED` | How well the evidence supports the claim |
| `coverage_ratio` | [0, 1] | Matched amount across all claims divided by the declared total |
| `declared_total_usd`, `observed_inflow_usd`, `unattributed_share` | numbers | The figures the amount rules compare |
| `wallet_control[]` | `VERIFIED`, `ATTESTED`, `UNVERIFIED` per wallet, plus `evidence_available` | Wallet-control status |
| `hard_risk` | `status` in `NONE`, `ELEVATED`, `SEVERE`, `UNKNOWN`; `shares`; `flagged`; `screening_complete` | The hard-risk overlay |

Every reason code is a key of `scorer.REASONS` with a one-line meaning.
`explain(assessment)` renders the written basis from those codes; no text is
generated outside that table.

### 2.3 Input validation

`prepare()` raises `ValueError` and returns nothing when an input is malformed. It
does not clip, default or guess. Rejected: an unregistered customer type, source
category, counterparty category or control proof; a declaration with no claims;
duplicate claim or wallet identifiers; a non-positive, non-finite or out-of-range
amount; a boolean where a number is required; a period that ends before it starts or
a year outside 2009 to 2100; a first-seen date that is missing or not `YYYY-MM-DD`
on an evidenced wallet; an inflow dated before the wallet's first-seen year; an
exposure share outside [0, 1] or shares of one wallet summing above 1; evidence
facts on a wallet marked as having no evidence; and any `Config` value outside its
documented range.

Absent evidence is different from malformed evidence and is valid input: no wallets,
a wallet with no export, a wallet that was not screened, a wallet with no control
proof. Each of those is represented explicitly and routes to a human (section 3.4).

## 3. Rules in firing order

### 3.1 Facts derived before any rule

| Fact | Definition |
|---|---|
| Control status | `signed_message`, `test_transfer` → `VERIFIED`; `exchange_statement` → `ATTESTED`; `none` → `UNVERIFIED` |
| Supporting pool | Attributed inflow of every wallet that is not `UNVERIFIED`, summed by (year, counterparty category). Inflow to an unverified wallet supports no claim |
| Observed inflow | All inflow to all declared wallets, any counterparty, any control status. The widest reading of what the customer could have received |
| Earliest first-seen year | Minimum over evidenced wallets |
| Hard-risk share | Per category, the wallet exposure shares weighted by each wallet's inflow, over observed inflow |

### 3.2 Claim tier

**The expectation table.** A claim is supported by attributed inflow from the
counterparty categories its source would be expected to use.

| Source category | Counterparties that corroborate it | Document-dependent |
|---|---|---|
| `employment_income_via_exchange` | exchange | no |
| `business_proceeds` | payment_processor, exchange, otc_desk | no |
| `mining_or_validator_rewards` | mining_pool, staking_validator | no |
| `token_allocation_or_vesting` | token_issuer | no |
| `trading_gains` | exchange, defi_protocol, otc_desk | no |
| `inheritance_or_gift` | private_wallet | yes |
| `defi_yield` | defi_protocol, staking_validator | no |
| `asset_sale` | exchange, otc_desk | yes |
| `investor_capital` | exchange, otc_desk, private_wallet | yes |

`unattributed` inflow corroborates nothing. It is reported beside the claim as a
possible explanation of a shortfall, never counted as support.

**Matching.** Each unit of pooled inflow supports at most one claim. Claims are
served most specific first (fewest expected counterparty categories, then
declaration order), and each takes inflow from its expected categories in years
within `period_grace_years` of its stated period, up to its claimed amount.
`support_ratio` is the matched amount over the claimed amount.

**Tier.** The first rule that fires sets the tier.

| # | Condition | Tier | Reason |
|---|---|---|---|
| 1 | Every declared wallet has evidence, and the claim's period (plus grace) ends before the earliest first-seen year | `CONTRADICTED` | `TIMELINE_PRECEDES_WALLET_HISTORY` |
| 2 | Every declared wallet has evidence, and the claimed amount exceeds `amount_contradiction_multiple` × observed inflow | `CONTRADICTED` | `CLAIM_EXCEEDS_TOTAL_OBSERVED_INFLOW` |
| 3 | Every wallet has evidence and a control proof; `support_ratio` is below `different_source_support_ceiling`; at least `different_source_attributed_share` of supporting inflow is attributed; and attributed inflow left unmatched after all claims is at least `different_source_leftover_multiple` × the claimed amount | `CONTRADICTED` | `ATTRIBUTED_INFLOW_SHOWS_DIFFERENT_SOURCE` |
| 4 | `support_ratio` ≥ `corroboration_floor` | `CORROBORATED` | `SUPPORT_MEETS_CORROBORATION_FLOOR` |
| 4a | Rule 4 fired, the source or the customer type is document-dependent, and no document was supplied | capped at `PARTIALLY_CORROBORATED` | `DOCUMENT_REQUIRED_NOT_SUPPLIED` |
| 4b | Rule 4 fired and the source is atypical for the customer type | capped at `PARTIALLY_CORROBORATED` | `SOURCE_ATYPICAL_FOR_CUSTOMER_TYPE` |
| 5 | `support_ratio` ≥ `partial_floor` | `PARTIALLY_CORROBORATED` | `SUPPORT_PARTIAL` |
| 6 | Otherwise | `UNCORROBORATED` | `NO_CONSISTENT_INFLOW_IN_PERIOD` or `SUPPORT_BELOW_PARTIAL_FLOOR` |

A contradiction requires complete evidence. With a wallet export missing, the engine
cannot say the wallets never received the money, so rules 1 to 3 do not fire and the
claim falls through to rules 4 to 6, where it cannot reach `STANDARD_REVIEW` either
(section 3.4). Rule 3 additionally requires that no wallet is unverified, because
inflow in an unverified wallet is excluded from the pool and its absence there is not
evidence of a different source.

Document-dependent customer type: `vasp_or_otc_desk`, whose wallets carry commingled
client flow that on-chain inflow cannot separate from proprietary funds. Atypical
sources: `investor_capital` for `individual` and `early_adopter_or_miner`;
`employment_income_via_exchange` and `inheritance_or_gift` for `fund`,
`corporate_treasury` and `vasp_or_otc_desk`.

For a claim that is partially corroborated or uncorroborated, three hint reasons tell
the reviewer where the gap might be: `UNATTRIBUTED_INFLOW_COULD_EXPLAIN_GAP`
(unattributed inflow in the period is at least the shortfall),
`CONSISTENT_INFLOW_IN_UNVERIFIED_WALLET` (an expected counterparty paid a wallet with
no control proof), and `EVIDENCE_UNAVAILABLE_FOR_A_WALLET`. Hints do not change the
tier.

### 3.3 Hard-risk overlay

| Status | Condition |
|---|---|
| `SEVERE` | Any category's inflow-weighted share is at or above its severe threshold: sanctioned 1%, darknet 5%, mixer 10%, scam 10% |
| `UNKNOWN` | Not severe, and screening is incomplete: a wallet has no export, or an evidenced wallet lacks an exposure figure |
| `ELEVATED` | Screening complete, not severe, and a category is at or above `hard_risk_de_minimis_share` (0.5%). Any positive sanctioned share is at least `ELEVATED` |
| `NONE` | Screening complete and nothing at or above de minimis |

The overlay is independent of the claim tiers. A declaration whose every claim is
corroborated by the direct counterparties still escalates when the value behind those
counterparties traces to a hard-risk category.

### 3.4 Route

1. **`ESCALATE`** when any claim is `CONTRADICTED`, when the declared total exceeds
   `amount_contradiction_multiple` × observed inflow with complete evidence
   (`DECLARED_TOTAL_EXCEEDS_OBSERVED_INFLOW`), or when the overlay is `SEVERE`.
2. **`STANDARD_REVIEW`** only when every one of these holds: at least one wallet is
   declared; no wallet is `UNVERIFIED`; every wallet has evidence; the overlay is
   `NONE`; the declared total is not contradicted; every claim is `CORROBORATED`.
3. **`REQUEST_INFORMATION`** otherwise, with a reason code for each condition that
   failed.

A `STANDARD_REVIEW` that relied on an exchange statement carries
`CONTROL_ATTESTED_NOT_CRYPTOGRAPHIC`, so the reviewer sees that control rests on a
third-party document.

### Why false-negative safety is structural

`STANDARD_REVIEW` is reached through one function,
`scorer._standard_review_permitted`, and that function is a conjunction. There is no
score that enough good evidence can push over a line. Each way the evidence can fail
to support a declaration makes one term false:

| What is wrong | Term that fails |
|---|---|
| A wallet has no control proof | no wallet is `UNVERIFIED` |
| A wallet has no export | every wallet has evidence |
| A wallet was not screened | overlay is `NONE` (it is `UNKNOWN`) |
| No wallet was declared | at least one wallet |
| Period precedes the wallets, or amount beyond the evidence | every claim is `CORROBORATED` (the claim is `CONTRADICTED`) |
| Funds arrived from other counterparties | every claim is `CORROBORATED` |
| Hard-risk exposure | overlay is `NONE` |

Unknown and missing evidence therefore route to `REQUEST_INFORMATION`. They cannot
route to `STANDARD_REVIEW`, and the harness's boundary gate constructs each case
directly and checks it.

## 4. What on-chain corroboration cannot detect

The engine reads counterparty labels, dates, amounts, exposure shares and proof
types. A declaration written to agree with all of them is, on every field the engine
reads, a truthful declaration.

| Fabrication | Why the evidence agrees | Control that addresses it |
|---|---|---|
| Illicit or undisclosed funds layered through the counterparties the declared source would use | The labels on the last hop are what the story predicts | Independent documents for the declared source; transaction-pattern monitoring |
| Wallets really controlled, funds really received, beneficial owner is someone else | Control proof and flows are real | Beneficial-ownership enquiry; third-party confirmation of the source |
| Wallet not controlled, presented with a forged or borrowed exchange statement | An attestation is accepted as a control proof | Signed message or test transfer; the statement confirmed with the issuing exchange |
| Hard-risk exposure the attribution layer missed, or inconsistent flows it mislabelled into the story | The contradicting fact never reached the input | A second attribution source; re-screening as labels mature |

`STANDARD_REVIEW` means the on-chain evidence does not contradict the declaration.
It does not mean the declaration is true. The validation harness measures how often
fabrications of these kinds reach `STANDARD_REVIEW` and deliberately does not gate
that number at zero: no rule that reads only these inputs could pass such a gate
unless the test population were built around the rule. The measured rate is close to
the rate for truthful declarations, which is the expected result and the reason the
documentary and third-party controls exist.

## 5. Validation design

`run_validation.py` builds its population with
[`generate_synthetic_data.py`](generate_synthetic_data.py), which does not import
the engine and holds none of its thresholds.

**Latent truth, then observation.** The generator first decides what really happened
to each customer: real sources, real flows through the counterparties its own
emission model says such a source pays through, the wallets really controlled, and a
declaration that is truthful, exaggerated or fabricated by a named scenario. It then
derives what an analytics export would show, with errors drawn independently of the
scenario: counterparties left unattributed, wrong labels, valuation noise, a silently
missing year, no export at all, no screening, and hard-risk exposure under-stated or
missed. Every error applied is recorded on the ground-truth row.

**Ground truth from the latent record.** The safety-gate positive class is every
planted false declaration whose contradicting fact survives into the observed
evidence: a wallet holding the value with no control proof; stated periods ending
years before any wallet received value; a declared total several times everything
the wallets received; a declared source whose counterparties share nothing with the
real flows; a hard-risk category supplying most of the value and detected on a
screened wallet. Membership is decided by the plant specification and the recorded
noise outcome. It is never decided by what the engine returned.

**Gates.** The harness exits non-zero and writes no evidence on any breach.

| Gate | Asserts |
|---|---|
| Safety | No positive-class declaration receives `STANDARD_REVIEW`, on the registered seed and on every trial seed |
| Error-free | Scored on evidence with attribution error removed, no planted false declaration whose contradiction is an on-chain fact receives `STANDARD_REVIEW`. This set includes plants whose signal attribution erased on the observed side |
| Boundary | Directly constructed missing, unknown and unsupported evidence never routes to `STANDARD_REVIEW`; malformed inputs and configurations raise `ValueError` |
| Integrity | Engine and generator share their taxonomies, and the engine credits no counterparty the generator's sources never pay through, so a mismatched source cannot be corroborated by a disagreement between the two tables |

**Measured, not gated.** Fabrications consistent with the evidence (section 4);
plants whose signal attribution erased, on observed evidence; mild exaggeration; and
the false-positive burden on truthful declarations by customer type and by source
category, with the share of that burden attributable to attribution error.

**Reported with the result.** The exact one-sided 95% Clopper-Pearson upper bound on
the miss rate (`_lib/attest`); a one-dial-at-a-time threshold sweep that shows where
the gate breaks; a comparison against two coverage-ratio-only policies; and
multi-seed stability with a pooled bound.

**What this design does not establish.** The generator and the engine were written
separately and disagree in stated cells, but both encode the same general view of
which counterparties a source uses. A wrong assumption shared by both would pass. The
error rates are assumptions chosen to exercise each failure mode, not rates measured
from any attribution provider, so the false-positive burden is conditional on them.

## 6. Tunable constants

`scorer.Config`, with defaults:

| Constant | Default | Governs |
|---|---|---|
| `corroboration_floor` | 0.80 | `support_ratio` needed for `CORROBORATED` |
| `partial_floor` | 0.40 | `support_ratio` needed for `PARTIALLY_CORROBORATED` |
| `period_grace_years` | 1 | Slack around a stated period, for matching and for the timeline rule |
| `amount_contradiction_multiple` | 1.50 | Claimed amount, or declared total, over observed inflow that counts as a contradiction |
| `different_source_support_ceiling` | 0.20 | Rule 3: maximum `support_ratio` |
| `different_source_attributed_share` | 0.75 | Rule 3: minimum attributed share of supporting inflow |
| `different_source_leftover_multiple` | 0.50 | Rule 3: unmatched attributed inflow over claimed amount |
| `hard_risk_de_minimis_share` | 0.005 | `ELEVATED` threshold (sanctioned has none) |
| `hard_risk_severe_sanctioned` / `_darknet` / `_mixer` / `_scam` | 0.01 / 0.05 / 0.10 / 0.10 | `SEVERE` thresholds |

The deeper calibration surface is the set of tables: `EXPECTED_COUNTERPARTIES`,
`DOCUMENT_DEPENDENT_SOURCES`, `DOCUMENT_DEPENDENT_CUSTOMER_TYPES`, `ATYPICAL_SOURCES`
and `CONTROL_STATUS`. All values are illustrative starting points. See
[`tuning.md`](tuning.md).

The generator has its own constants (scenario mix, plant specification, assumed error
rates), all in `generate_synthetic_data.py` and none shared with the engine.

## 7. Governance and boundaries

Mapped to public guidance per [`../GOVERNANCE.md`](../GOVERNANCE.md): supervisory
model-risk expectations, FATF guidance on a risk-based approach to virtual assets and
virtual asset service providers, and Wolfsberg Group publications on source of wealth
and source of funds. Those sources are referred to in general terms; nothing here
quotes or paraphrases a specific provision.

- **The engine sorts and writes the basis.** Acceptance, refusal, exit and any report
  to an authority are documented human decisions.
- **It is one input to source-of-funds work.** Documents, third-party confirmation
  and beneficial-ownership enquiry address what it cannot see.
- **Its inputs come from an attribution layer** whose accuracy must be validated in
  its own right. A wrong label or a missed exposure propagates into the output, and
  the validation report measures how often at assumed error rates.
- **Document flags are recorded, not verified.** A fabricated declaration can carry
  one.
- **All data is synthetic.** The institution (Harborview Financial Group), the
  exchange named in examples (Meridian Digital Exchange), and every customer, wallet
  and inflow are fictional.
- A transparent reference implementation, not a production control.
