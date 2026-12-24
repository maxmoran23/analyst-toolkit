# Tuning — recalibrating the operating point

The thresholds in `scorer.Config` and the tables beside it (which counterparties
corroborate which source, which sources need a document, which control proofs count)
are a conservative posture validated on synthetic data. They are a starting point,
not a production calibration. Recalibrate against declarations your own reviewers
have already worked, and record every change.

> **In plain terms:** The dials below decide how much matching inflow a claim needs,
> how much slack a stated period gets, how far a claimed amount may exceed what the
> wallets received, and how much hard-risk exposure is tolerated. Most of them only
> move workload. Two of them, if loosened far enough, let contradicted declarations
> into the light-touch queue, and the table says which and where.

## The dials

Break points and figures are from the committed seed-42 sweep
([`evidence/threshold-sweep.csv`](evidence/threshold-sweep.csv)), one dial moved at a
time on 6,000 customers with 1,353 in the positive class.

| Constant | Default | Loosen it → | Where the safety gate breaks |
|---|---|---|---|
| `corroboration_floor` | 0.80 | Lower: more claims `CORROBORATED`, more truthful and more fabricated-but-consistent declarations at `STANDARD_REVIEW` | Not in the tested range 0.50 to 0.95. At 0.50, 35.4% of mildly exaggerated declarations reach `STANDARD_REVIEW` against 6.4% at the default |
| `partial_floor` | 0.40 | Lower: more `PARTIALLY_CORROBORATED`, fewer `UNCORROBORATED`. Changes the tier a reviewer sees, never the route | Cannot break it: neither tier permits `STANDARD_REVIEW` |
| `period_grace_years` | 1 | Higher: inflow further from the stated period counts as support, and the timeline rule needs a longer gap | **Breaks at 3** (6 positives at `STANDARD_REVIEW`) and at 5 (23). At 2 the gate holds but 14 fewer positives are escalated |
| `amount_contradiction_multiple` | 1.50 | Higher: fewer amount contradictions, so fewer escalations | Not in the tested range 1.25 to 12. An over-declared claim that is no longer contradicted is still unsupported. Escalated positives fall from 932 to 670 at 12 |
| `different_source_support_ceiling`, `_attributed_share`, `_leftover_multiple` | 0.20, 0.75, 0.50 | Stricter conditions: fewer different-source contradictions, more `REQUEST_INFORMATION` in place of `ESCALATE` | Cannot break it: a claim the rule no longer contradicts is still uncorroborated |
| `hard_risk_de_minimis_share` | 0.005 | Higher: small exposure stops blocking `STANDARD_REVIEW` | Holds to 0.20 with the severe thresholds raised alongside. **Breaks at 0.30** (3) and 0.50 (41) |
| `hard_risk_severe_sanctioned` / `_darknet` / `_mixer` / `_scam` | 0.01 / 0.05 / 0.10 / 0.10 | Higher: exposure that escalated now only blocks | On their own they move declarations between `ESCALATE` and `REQUEST_INFORMATION`. The gate breaks only when the de minimis share rises with them |

The gate breaks where a dial crosses the plant specification in
`generate_synthetic_data.py`: planted timelines end 2 to 6 years before the first
wallet activity, and planted hard-risk shares run from 45% to 95% before detection
loss. Those margins are choices about what counts as a material contradiction. A
deployment with a different view of materiality changes the specification first and
the dial second, and records both.

**Dependencies enforced by `validate_config`:** `partial_floor` ≤
`corroboration_floor`; `different_source_support_ceiling` ≤ `partial_floor`; every
share in [0, 1]; `period_grace_years` in [0, 10]; `amount_contradiction_multiple` in
[1, 100]. A configuration outside those ranges raises `ValueError`.

## The tables

| Table | What changing it does | Caution |
|---|---|---|
| `EXPECTED_COUNTERPARTIES` | Adding a counterparty to a source lets more inflow corroborate it | Every addition is a new way for a mismatched story to be corroborated. The integrity gate fails if the engine credits a counterparty the generator's sources never pay through |
| `DOCUMENT_DEPENDENT_SOURCES`, `DOCUMENT_DEPENDENT_CUSTOMER_TYPES` | Removing an entry lets on-chain inflow alone corroborate that source or customer type | These are the sources where the ledger says least about origin |
| `ATYPICAL_SOURCES` | Removing an entry lets that source be `CORROBORATED` for that customer type | Policy, not statistics |
| `CONTROL_STATUS` | Mapping `exchange_statement` to `UNVERIFIED` closes the forged-statement route measured in section 7 of the report | Every truthful customer who can only produce a statement is then held until the statement is confirmed |

The generator's emission model pays some sources through counterparties the engine
does not credit (for example business proceeds received directly from private
wallets, or an asset sale settled wallet to wallet). Those cells cost truthful
customers a corroboration and are listed by the integrity gate in section 6 of
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md). Crediting them
lowers the burden and widens what a fabricated story can match.

## How to read the result

| Report figure | Read it as |
|---|---|
| Positives at `STANDARD_REVIEW`, with the one-sided 95% bound (sections 3 and 6) | The gate. Must be zero |
| Error-free gate (section 6) | Whether a miss would be the rules or the inputs. Must be zero |
| Truthful declarations held, by customer type and by source (section 4) | The workload the setting creates, and where it falls |
| Truthful `STANDARD_REVIEW` rate on error-free evidence (section 4.5) | How much of the burden better attribution would remove. No dial reaches the rest |
| Fabricated-but-consistent at `STANDARD_REVIEW` (section 7) | A base rate, not a detection rate. It follows the truthful rate whatever the dials say. Do not tune toward it |
| Coverage-ratio baselines (section 5.1) | What the structural checks add over a single ratio, and what they cost |

## The attribution dependency

Inflow labels and exposure shares come from a chain-analytics layer with its own
error. On the synthetic population, half of the truthful burden disappears when the
same declarations are scored on error-free evidence, and every planted hard-risk
case that reached `STANDARD_REVIEW` was one whose exposure the attribution layer
failed to detect. No constant in `scorer.Config` reaches either effect.
Sample the provider's labels against cases you have resolved, and replace the
assumed error rates in `generate_synthetic_data.py` with measured ones before
reading the burden figures as a forecast.

## Procedure

1. Assemble declarations your reviewers have already resolved, with the evidence
   facts as they stood at the time and the reviewer's conclusion.
2. Run the scorer over them. Compare routes with outcomes: which contradicted or
   unsupported declarations did the engine hold, and which accepted ones did it hold
   without need.
3. Set the expectation table and the document rules from your own policy and your
   provider's label taxonomy. Map every provider label to a registered counterparty
   category, and map anything you cannot place to `unattributed`.
4. Move one dial at a time. Re-run `run_validation.py` after each change. A change
   that breaches any gate is rejected.
5. Read the burden tables before and after. A change that lowers the held share by
   admitting more mildly exaggerated or fabricated-but-consistent declarations needs
   an explicit rationale.
6. Record the change, the old and new values, the resolved-case result, the
   validation figures before and after, and who approved it.

## What not to do

- Do not raise `period_grace_years` or the hard-risk thresholds to cut volume without
  re-running the gate. Those are the two dials that break it.
- Do not treat `unattributed` inflow as support. It is the largest pool in most
  wallets and it carries no information about source.
- Do not add a route to `STANDARD_REVIEW` that bypasses the conjunction, such as a
  coverage ratio above some level. Section 5.1 of the report shows what that misses.
- Do not read a `STANDARD_REVIEW` as verification of the declared source, and do not
  drop documentary checks for declarations that receive it.
- Do not tune the generator's scenario mix, plant specification or error rates to
  improve the figures. They describe the world being tested, not the engine.
- Do not count the document flag as evidence. The engine records that a document was
  supplied and nothing about what it says.
