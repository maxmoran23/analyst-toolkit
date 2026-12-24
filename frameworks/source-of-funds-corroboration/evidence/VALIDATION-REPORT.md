# Validation Report — Source-of-Funds Corroboration Framework

> ILLUSTRATIVE / SYNTHETIC. Figures are produced by running the reference engine over a seeded, fully synthetic population generated from a latent truth. No real customer, wallet, address or list entry is represented. Numbers are emitted by `run_validation.py`, not authored.

**Run:** seed `42` · 6,000 customers · git `ab15330` · 2026-12-24 07:30 UTC

**Headline:** of **1,353** planted declarations that the observed evidence contradicts or fails to support, **0** received STANDARD_REVIEW (exact one-sided 95% upper bound on the miss rate **0.22%**). **33.4%** of truthful declarations reached STANDARD_REVIEW; the rest were asked for information or escalated.

**Read the headline with its limit.** Fabricated declarations that match everything the wallets show are outside that gate, because on-chain corroboration cannot detect them. **242 of 686** (35.3%) such declarations in this population received STANDARD_REVIEW, against 33.4% of truthful ones (section 7).

## 1. Methodology summary
A customer declares one or more sources of funds, each with a category, an amount and a period, and lists wallets with a control-proof type. The engine pools attributed inflow from wallets that carry a control proof, matches it to each claim by expected counterparty and period, and assigns a tier: CORROBORATED, PARTIALLY_CORROBORATED, UNCORROBORATED or CONTRADICTED. A claim is CONTRADICTED when its stated period ends before any declared wallet received value, when its amount exceeds everything the wallets received, or when well-attributed wallets show funds of that size arriving from other counterparty types. A hard-risk overlay reads sanctioned, mixer, darknet and scam exposure shares. The route is STANDARD_REVIEW only when every wallet has evidence and a control proof, screening is complete and clean, nothing is contradicted and every claim is CORROBORATED. Anything missing or unknown fails that conjunction. Full specification: `METHODOLOGY.md`.

## 2. Synthetic-population construction
6,000 customers from `generate_synthetic_data.py`, which does not import the engine and holds none of its thresholds.

**Latent truth first.** Each customer gets real sources of funds, real flows through the counterparty types that kind of source pays through, wallets, and a declaration built from that truth by one scenario:

| Scenario | Declaration | Mix |
| --- | --- | --- |
| `truthful` | true sources, amounts and periods, within ordinary recall error | 60.0% |
| `exaggerated_mild` | true sources; one amount inflated 1.15x to 1.6x | 5.0% |
| `exaggerated_gross` | true sources; declared total 3x to 12x everything the wallets received | 5.0% |
| `source_mismatch` | largest source declared as a category that pays through entirely different counterparties than the funds really used | 5.0% |
| `timeline_impossible` | true categories and amounts; every stated period ends two or more years before any declared wallet first received value | 4.5% |
| `uncontrolled_wallet` | the wallet holding most of the value belongs to someone else; the story is written from its public history | 5.0% |
| `hard_risk_dominated` | story matches the direct counterparties; 45% to 95% of the value traces to a hard-risk category | 5.0% |
| `layered_consistent` | illicit or undisclosed origin, layered so the funds arrive through exactly the counterparties the declared source would use | 7.0% |
| `third_party_front` | wallets genuinely controlled, flows match the story, but the funds belong to an undisclosed third party | 3.5% |

The mix is enriched for testing. It is not an estimate of how often customers lie.

**Observed evidence second.** The engine never sees the latent record. It sees an attribution layer's account of it, with errors drawn independently of the scenario: a counterparty left unattributed (from 6% of exchange rows to 80% of private-wallet rows, times 1.4 for early adopters), a wrong label on 4% of rows, every amount multiplied by 0.88-1.12, one year silently missing for 5% of wallets, no export at all for 3%, no exposure screening for 2%, and planted hard-risk exposure missed entirely 15% of the time. These rates are assumptions chosen to exercise each failure mode. They are not measured vendor error rates.

**Ground truth from the latent record and the recorded noise outcome.** A planted false declaration is in the positive class when its contradicting fact is still in the observed evidence: a declared total 3x to 12x the true inflow; a stated period ending 2 to 6 years before the first wallet received value; a declared source whose counterparties share nothing with the true flows; an uncontrolled wallet with no control proof; a true hard-risk share of 45% to 95% that the attribution layer detected on a screened wallet. When attribution erased the fact (exposure missed or never screened, or mislabelled value worth 25% or more of the claim landing inside the declared story) the declaration moves to `signal_erased_by_attribution`. No class boundary uses an engine threshold or an engine output.

| Ground-truth class | Customers | Gated |
| --- | --- | --- |
| `consistent_by_construction` | 630 | measured, not gated (section 7) |
| `contradicted_or_unsupported` | 1,353 | **yes: zero at STANDARD_REVIEW** |
| `mild_exaggeration` | 314 | measured, not gated |
| `signal_erased_by_attribution` | 56 | measured on observed evidence; gated on error-free evidence (section 6) |
| `truthful` | 3,647 | false-positive burden measured |

## 3. Operating-point results
- Planted contradicted-or-unsupported declarations: **1,353**; routed STANDARD_REVIEW: **0** (recall 1.0000)
- Truthful declarations: 3,647; reached STANDARD_REVIEW: 1,219 (33.4%); held for information or escalated: 2,428 (66.6%)
- Confusion, positive class against truthful — TP 1,353 · FP 2,428 · TN 1,219 · FN 0

| Route | Customers | Share |
| --- | --- | --- |
| STANDARD_REVIEW | 1,481 | 24.7% |
| REQUEST_INFORMATION | 3,297 | 54.9% |
| ESCALATE | 1,222 | 20.4% |

| Ground-truth class | Customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE |
| --- | --- | --- | --- | --- |
| `consistent_by_construction` | 630 | 228 | 374 | 28 |
| `contradicted_or_unsupported` | 1,353 | 0 | 421 | 932 |
| `mild_exaggeration` | 314 | 20 | 234 | 60 |
| `signal_erased_by_attribution` | 56 | 14 | 34 | 8 |
| `truthful` | 3,647 | 1,219 | 2,234 | 194 |

## 4. Per-category results
### 4.1 Positive class by plant

| Plant | Contradicting fact | Customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Most common leading reason |
| --- | --- | --- | --- | --- | --- | --- |
| `exaggerated_gross` | declared amount against total observed inflow | 280 | 0 | 11 | 269 | `CLAIM_CONTRADICTED` |
| `hard_risk_dominated` | hard-risk exposure share | 274 | 0 | 0 | 274 | `HARD_RISK_SEVERE` |
| `source_mismatch` | counterparty labels against the declared source | 268 | 0 | 125 | 143 | `CLAIM_CONTRADICTED` |
| `timeline_impossible` | stated period against wallet first-seen dates | 256 | 0 | 16 | 240 | `CLAIM_CONTRADICTED` |
| `uncontrolled_wallet` | control proof for the wallet holding the value | 275 | 0 | 269 | 6 | `WALLET_CONTROL_UNVERIFIED` |

A plant routed REQUEST_INFORMATION rather than ESCALATE is still held: the evidence failed to support it without positively contradicting it, usually because another injected error (a missing export, an unverified second wallet) removed the certainty a contradiction needs.

### 4.2 False-positive burden on truthful declarations, by customer type

| Customer type | Truthful customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Held |
| --- | --- | --- | --- | --- | --- |
| `corporate_treasury` | 584 | 163 | 390 | 31 | 72.1% |
| `early_adopter_or_miner` | 635 | 169 | 443 | 23 | 73.4% |
| `fund` | 560 | 143 | 380 | 37 | 74.5% |
| `individual` | 1,445 | 602 | 759 | 84 | 58.3% |
| `vasp_or_otc_desk` | 423 | 142 | 262 | 19 | 66.4% |
| **All** | 3,647 | 1,219 | 2,234 | 194 | 66.6% |

### 4.3 False-positive burden on truthful declarations, by largest declared source

| Largest declared source | Truthful customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Held |
| --- | --- | --- | --- | --- | --- |
| `asset_sale` | 319 | 44 | 258 | 17 | 86.2% |
| `business_proceeds` | 493 | 157 | 312 | 24 | 68.2% |
| `defi_yield` | 385 | 150 | 214 | 21 | 61.0% |
| `employment_income_via_exchange` | 470 | 243 | 197 | 30 | 48.3% |
| `inheritance_or_gift` | 172 | 5 | 157 | 10 | 97.1% |
| `investor_capital` | 207 | 44 | 157 | 6 | 78.7% |
| `mining_or_validator_rewards` | 391 | 114 | 264 | 13 | 70.8% |
| `token_allocation_or_vesting` | 340 | 97 | 208 | 35 | 71.5% |
| `trading_gains` | 870 | 365 | 467 | 38 | 58.1% |

Claim-level tiers for the claims of truthful customers:

| Source category | Claims | CORROBORATED | PARTIALLY_CORROBORATED | UNCORROBORATED | CONTRADICTED | Corroborated |
| --- | --- | --- | --- | --- | --- | --- |
| `asset_sale` | 473 | 115 | 172 | 171 | 15 | 24.3% |
| `business_proceeds` | 725 | 355 | 166 | 184 | 20 | 49.0% |
| `defi_yield` | 625 | 413 | 118 | 85 | 9 | 66.1% |
| `employment_income_via_exchange` | 663 | 492 | 84 | 69 | 18 | 74.2% |
| `inheritance_or_gift` | 268 | 6 | 27 | 211 | 24 | 2.2% |
| `investor_capital` | 371 | 118 | 104 | 144 | 5 | 31.8% |
| `mining_or_validator_rewards` | 626 | 246 | 197 | 170 | 13 | 39.3% |
| `token_allocation_or_vesting` | 593 | 251 | 159 | 133 | 50 | 42.3% |
| `trading_gains` | 1,400 | 858 | 256 | 258 | 28 | 61.3% |

### 4.4 Why truthful declarations were held
2,428 truthful customers did not reach STANDARD_REVIEW. A customer can carry several reasons, so shares do not sum to 100%.

| Reason code | Truthful customers held | Share of held |
| --- | --- | --- |
| `CLAIM_NOT_FULLY_CORROBORATED` | 2,143 | 88.3% |
| `SUPPORT_PARTIAL` | 994 | 40.9% |
| `UNATTRIBUTED_INFLOW_COULD_EXPLAIN_GAP` | 918 | 37.8% |
| `NO_CONSISTENT_INFLOW_IN_PERIOD` | 756 | 31.1% |
| `SUPPORT_BELOW_PARTIAL_FLOOR` | 524 | 21.6% |
| `WALLET_CONTROL_UNVERIFIED` | 461 | 19.0% |
| `CONSISTENT_INFLOW_IN_UNVERIFIED_WALLET` | 301 | 12.4% |
| `WALLET_EVIDENCE_UNAVAILABLE` | 203 | 8.4% |
| `DOCUMENT_REQUIRED_NOT_SUPPLIED` | 191 | 7.9% |
| `EVIDENCE_UNAVAILABLE_FOR_A_WALLET` | 185 | 7.6% |
| `CLAIM_CONTRADICTED` | 177 | 7.3% |
| `HARD_RISK_SCREENING_UNAVAILABLE` | 114 | 4.7% |
| `ATTRIBUTED_INFLOW_SHOWS_DIFFERENT_SOURCE` | 107 | 4.4% |
| `DECLARED_TOTAL_EXCEEDS_OBSERVED_INFLOW` | 79 | 3.2% |
| `CLAIM_EXCEEDS_TOTAL_OBSERVED_INFLOW` | 70 | 2.9% |
| `HARD_RISK_ELEVATED` | 69 | 2.8% |
| `HARD_RISK_SEVERE` | 8 | 0.3% |

### 4.5 How much of the burden is attribution error
Scored on error-free evidence (true labels, true amounts, nothing missing, true exposure), **66.4%** of truthful declarations reach STANDARD_REVIEW, against 33.4% on observed evidence. The gap is what the assumed attribution errors cost. What remains held on error-free evidence (33.6%) is the design: wallets with no control proof, sources that need a document, real hard-risk exposure, honest recall and period error, and real flows through counterparties the expectation table does not credit (section 6, integrity gate).

## 5. Threshold-sensitivity analysis
One dial moved at a time on the registered population; every other constant stays at its default. The same prepared facts are assessed under each setting. `op` marks the operating point.

| Dial | Value | op | Positives at STANDARD_REVIEW | Positives escalated | Truthful at STANDARD_REVIEW | Truthful escalated | Mild exaggeration at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `corroboration_floor` | 0.5 |  | 0 | 932 | 47.2% | 5.3% | 35.4% | 47.8% |
| `corroboration_floor` | 0.65 |  | 0 | 932 | 40.1% | 5.3% | 27.4% | 41.4% |
| `corroboration_floor` | 0.8 | op | 0 | 932 | 33.4% | 5.3% | 6.4% | 35.3% |
| `corroboration_floor` | 0.9 |  | 0 | 932 | 24.6% | 5.3% | 1.0% | 24.6% |
| `corroboration_floor` | 0.95 |  | 0 | 932 | 17.2% | 5.3% | 0.6% | 15.4% |
| `period_grace_years` | 0 |  | 0 | 932 | 31.9% | 5.6% | 6.0% | 33.7% |
| `period_grace_years` | 1 | op | 0 | 932 | 33.4% | 5.3% | 6.4% | 35.3% |
| `period_grace_years` | 2 |  | 0 | 918 | 33.5% | 5.2% | 6.4% | 35.6% |
| `period_grace_years` | 3 |  | 6 | 883 | 33.5% | 5.3% | 6.4% | 35.1% |
| `period_grace_years` | 5 |  | 23 | 816 | 33.3% | 5.1% | 6.4% | 35.0% |
| `amount_contradiction_multiple` | 1.25 |  | 0 | 939 | 33.4% | 6.8% | 6.4% | 35.3% |
| `amount_contradiction_multiple` | 1.5 | op | 0 | 932 | 33.4% | 5.3% | 6.4% | 35.3% |
| `amount_contradiction_multiple` | 2 |  | 0 | 928 | 33.4% | 4.4% | 6.4% | 35.3% |
| `amount_contradiction_multiple` | 4 |  | 0 | 898 | 33.4% | 3.9% | 6.4% | 35.3% |
| `amount_contradiction_multiple` | 12 |  | 0 | 670 | 33.4% | 3.6% | 6.4% | 35.3% |
| `hard_risk_floor` | 0.005 | op | 0 | 932 | 33.4% | 5.3% | 6.4% | 35.3% |
| `hard_risk_floor` | 0.05 |  | 0 | 932 | 33.8% | 5.3% | 6.4% | 35.9% |
| `hard_risk_floor` | 0.2 |  | 0 | 930 | 34.1% | 5.1% | 6.4% | 36.3% |
| `hard_risk_floor` | 0.3 |  | 3 | 919 | 34.1% | 5.1% | 6.4% | 36.3% |
| `hard_risk_floor` | 0.5 |  | 41 | 804 | 34.1% | 5.1% | 6.4% | 36.3% |

- `corroboration_floor`: share of a claim that consistent attributed inflow must cover.
- `period_grace_years`: years of slack around a stated period, for matching and for the timeline rule.
- `amount_contradiction_multiple`: claimed amount / total observed inflow above which a claim is contradicted.
- `hard_risk_floor`: de minimis share and every severe threshold raised to at least this value.

The gate breaks at these settings: `period_grace_years` = 3 (6 misses); `period_grace_years` = 5 (23 misses); `hard_risk_floor` = 0.3 (3 misses); `hard_risk_floor` = 0.5 (41 misses). A deployment that moves a dial toward those values gives up the zero-miss result, and `tuning.md` says so beside each dial.

### 5.1 Comparison against a coverage ratio alone
Two single-number policies on the same records, each sending a declaration to STANDARD_REVIEW when its coverage figure is at or above 0.80.

| Policy | What it reads | Positives at STANDARD_REVIEW | Miss rate | Miss rate ≤ (95%) | Truthful at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW |
| --- | --- | --- | --- | --- | --- | --- |
| `engine` | the rule set | 0 of 1,353 | 0.00% | 0.22% | 33.4% | 35.3% |
| `raw_inflow_coverage` | total inflow to declared wallets / declared total, any counterparty, any wallet | 988 of 1,353 | 73.02% | 75.01% | 92.5% | 91.2% |
| `matched_coverage` | the engine's coverage ratio alone, without the control, evidence, timeline, amount or hard-risk checks | 137 of 1,353 | 10.13% | 11.58% | 48.3% | 49.9% |

Misses by plant:

| Policy | `exaggerated_gross` | `hard_risk_dominated` | `source_mismatch` | `timeline_impossible` | `uncontrolled_wallet` |
| --- | --- | --- | --- | --- | --- |
| `engine` | 0 of 280 | 0 of 274 | 0 of 268 | 0 of 256 | 0 of 275 |
| `raw_inflow_coverage` | 0 of 280 | 252 of 274 | 256 of 268 | 229 of 256 | 251 of 275 |
| `matched_coverage` | 0 of 280 | 137 of 274 | 0 of 268 | 0 of 256 | 0 of 275 |

Against raw inflow coverage, the rule set misses fewer planted declarations and sends fewer truthful declarations to STANDARD_REVIEW (0 against 988 misses in 1,353; 33.4% against 92.5% of truthful declarations at STANDARD_REVIEW). Against matched coverage alone, the rule set misses fewer planted declarations and sends fewer truthful declarations to STANDARD_REVIEW (0 against 137 misses in 1,353; 33.4% against 48.3% of truthful declarations at STANDARD_REVIEW). Each comparison is a trade: fewer misses, bought with more information requests on truthful customers.

## 6. False-negative safety argument
**Statistical bound.** 0 misses were observed among 1,353 labelled planted contradicted-or-unsupported declarations. Observing zero failures is not a guarantee of a zero failure rate: the exact one-sided 95% Clopper-Pearson upper bound on the miss rate is **0.2212%** (recall at least **99.7788%**) *on this synthetic population*. The bound is a property of the sample size, not a promise about live data — it tightens only by testing more true cases.

1. Of 1,353 planted declarations in the positive class, **0 received STANDARD_REVIEW** on the registered seed.
2. The safety is structural. STANDARD_REVIEW is a conjunction, and each plant breaks a different term: an uncontrolled wallet has no control proof; an impossible timeline and an amount beyond the evidence are contradictions; a mismatched source leaves the claim without consistent inflow; detected hard-risk exposure fails the overlay.
3. **Error-free gate.** Scored on evidence with attribution error removed, **0** of 1,409 planted false declarations whose contradiction is an on-chain fact reached STANDARD_REVIEW. That set includes the plants attribution erased on the observed side, so the misses reported for them in section 7 are attributable to attribution error and not to the rules.
4. **Boundary gate.** 13 directly constructed cases of missing, unknown or unsupported evidence were confirmed not to reach STANDARD_REVIEW, and 27 malformed inputs and configurations were confirmed to raise ValueError.
5. **Integrity gate.** The engine credits no counterparty that the generator's sources never pay through, so a mismatched-source plant cannot be corroborated by a table disagreement. The reverse differs on purpose: the generator pays `business_proceeds` through private_wallet; `token_allocation_or_vesting` through exchange; `inheritance_or_gift` through exchange; `asset_sale` through private_wallet, none of which the engine credits. Those cells cost truthful customers a corroboration and are part of the burden in section 4.
6. Enforced as build gates. `run_validation.py` exits non-zero on any breach, on the registered seed or any trial seed, and writes no evidence.

## 7. What on-chain corroboration cannot detect
These declarations are false and the engine is not expected to catch them. They are measured and deliberately not gated at zero: a gate here would only be passable by building the population around the engine.

| Class | Mechanism | Customers | STANDARD_REVIEW | Rate | Control that would detect it |
| --- | --- | --- | --- | --- | --- |
| `consistent_by_construction` | `layered_consistent`: funds layered to arrive through the counterparties the declared source uses | 400 | 152 | 38.0% | independent documents for the declared source; transaction-pattern monitoring |
| `consistent_by_construction` | `third_party_front`: wallets really controlled, flows match; the beneficial owner is someone else | 198 | 59 | 29.8% | beneficial-ownership enquiry; third-party confirmation of the source |
| `consistent_by_construction` | `uncontrolled_wallet`: wallet not controlled, presented with a forged or borrowed exchange statement | 32 | 17 | 53.1% | signed message or test transfer; statement confirmed with the issuing exchange |
| `signal_erased_by_attribution` | `hard_risk_dominated`: hard-risk exposure exists but was not detected, or the funded wallets were not screened | 50 | 14 | 28.0% | a second attribution source; re-screening as labels mature |
| `signal_erased_by_attribution` | `source_mismatch`: inconsistent counterparties were mislabelled into the declared story | 6 | 0 | 0.0% | a second attribution source; documents for the declared source |
| **All** | | 686 | 242 | 35.3% | |

For reference, 33.4% of truthful declarations reached STANDARD_REVIEW. A fabricated declaration that matches the wallets is routed like a truthful one because, on every field the engine reads, it is one. The rate above is a base rate, not a detection rate, and the difference between it and the truthful rate reflects the mix of customer types and sources in each class.

**Stated plainly: on-chain corroboration cannot detect a fabricated source of funds that is consistent with the on-chain evidence.** STANDARD_REVIEW means the evidence does not contradict the story. It does not mean the story is true. The controls that address this class are outside the engine: independent documents, third-party confirmation, beneficial-ownership enquiry, and a second attribution source.

Mild exaggeration (1.15x to 1.6x on one claim) is also outside the gate: 20 of 314 (6.4%) reached STANDARD_REVIEW. Part of that range sits inside valuation noise.

## 8. Multi-seed stability
4 independently seeded populations of 6,000 customers. The safety gate applies to each.

| Seed | Positives | At STANDARD_REVIEW | Miss rate ≤ (95%) | Truthful at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW | Raw-coverage misses | Matched-coverage misses |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 42 | 1,353 | 0 | 0.22% | 33.4% | 35.3% | 988 | 137 |
| 43 | 1,308 | 0 | 0.23% | 33.0% | 34.1% | 945 | 132 |
| 44 | 1,293 | 0 | 0.23% | 33.5% | 33.6% | 922 | 120 |
| 45 | 1,411 | 0 | 0.21% | 33.7% | 36.2% | 1,032 | 130 |

Across seeds: 0 misses in 5,365 positives (pooled exact one-sided 95% upper bound 0.056%); truthful STANDARD_REVIEW rate 33.0% to 33.7%; undetectable STANDARD_REVIEW rate 33.6% to 36.2%.

## 9. Volume / funnel impact
6,000 declarations → 1,481 STANDARD_REVIEW (24.7%) · 3,297 REQUEST_INFORMATION (54.9%) · 1,222 ESCALATE (20.4%). Every route goes to a human; the engine decides how much scrutiny, not the outcome. These shares follow the enriched test mix and say nothing about a real book of customers.

## 10. Limitations
- **The gate covers contradicted or unsupported declarations only.** A fabricated declaration consistent with the on-chain evidence is not detected: 242 of 686 reached STANDARD_REVIEW here (section 7). No tuning of this engine changes that.
- **The positive class is defined by a plant specification.** Its margins (3x and above for amounts, two years and above for timelines, 45% and above for hard-risk share) are stated choices in the generator. Section 5 shows where the engine's dials meet them. Falsehoods inside those margins, such as mild exaggeration, are measured and not gated.
- **Error rates are assumptions.** Label loss, mislabelling, missing periods and missed exposure are set to exercise each failure mode, not measured from any attribution vendor. The false-positive burden and the erased-signal counts are conditional on them.
- **The generator and the engine share public domain knowledge.** The emission model and the expectation table were written separately and differ in the cells listed in section 6, but both encode the same general view of which counterparties a source uses. A shared wrong assumption would not be exposed by this harness.
- **The scenario mix is enriched.** Route shares and the composition of the STANDARD_REVIEW queue are not estimates for a real customer book. Rates within a class (truthful burden, undetectable base rate) do not depend on the mix.
- **Documents are recorded, not verified.** A fabricated declaration supplies a document flag as often as a truthful one in this population, and the engine cannot tell the difference.
- **Year-level periods and USD totals.** The input contract carries inflow by calendar year and counterparty category. Velocity, structuring and pass-through patterns are not visible at that grain and are not tested.
- The engine sorts and writes the basis. Acceptance, refusal, exit and any report to an authority are documented human decisions.
- A transparent reference implementation, not a production control.

## 11. Reproduction
```bash
python3 run_validation.py --seed 42 --customers 6000 --trials 4
```
