# Tuning — recalibrating the operating point

The thresholds in `scorer.Config`, the category severities, and the propagation
`hop_decay` are a conservative posture validated on synthetic data — a starting
point, not a production calibration. Recalibrate against labelled cases from your own
chain-analytics feed, and record every change.

> **In plain terms:** The dials below decide how close, how much, and how serious an
> exposure has to be before a flag is kept versus cleared. Set them by testing
> against addresses your investigators have already dispositioned — find the setting
> that clears the most non-actionable flags while still catching every genuinely
> risky address — and write down why.

## The dials

| Constant | Default | Raise it → |
|---|---|---|
| `escalate_floor` | 0.30 | fewer escalations (need stronger exposure) |
| `dilution_floor` | 0.04 | more flags cleared as too-remote (riskier) |
| `max_actionable_hops` | 4 | fewer flags cleared on distance (more conservative) |
| `deminimis_fraction` | 0.02 | more flags cleared as immaterial (riskier) |
| `review_high` / `review_medium` | 0.12 / 0.05 | shift analyst priority bands |

**Deeper surface:** the `CATEGORY_SEVERITY` table in `scorer.py` (which on-chain
categories are how serious) and the `hop_decay` in `_lib/graph.py` (how fast taint
attenuates per hop). These should reflect your risk appetite and your analytics
vendor's attribution semantics.

## Two populations, three gates

`run_validation.py` scores two synthetic populations and exits non-zero if any gate
is breached. Re-run it after every change to a dial.

| Gate | What it asserts | What a breach means |
|---|---|---|
| FN-safety (constructed population) | No address generated as high-risk is auto-cleared | A rule no longer behaves as specified |
| Absent distance | An unpublished hop distance does not auto-clear | Rule 4 was removed or reordered |
| Stress structural (stress population) | No truly tainted address is auto-cleared when scored on its error-free features | A clear cause now reaches material, proximate, unbroken exposure even with correct inputs |

The constructed population is built around the default thresholds, so it is a
regression test, not a calibration target: it will report recall 1.0 for any setting
that leaves the generated high-risk region untouched. The stress population is the
one that responds to the dials.

### How to read the stress result

| Report figure (section 7) | Read it as |
|---|---|
| Misses on observed features, with the one-sided 95% bound | What the assumed attribution errors cost at this setting. Not zero by design. |
| Misses on error-free features | The gate. Must be zero. |
| Misses by injected cause | Which input failure to fix first. A cause that dominates is an attribution-feed problem, not a threshold problem. |
| Head-to-head against the naive cutoff (7.4) | Whether the named causes earn their complexity on recall and volume. At the defaults they do not: the rule set misses more and reviews more than the cutoff. |
| Stratum table (7.5) | Latent taint below the materiality line, and how much of it the engine clears with correct inputs. |
| Six-seed table (7.6) | The same head-to-head on the tuning seeds and the held-out seeds, with the rule set re-scored at the hop limit moved to the trace horizon. Read a tuning change here, not on one seed. |
| Clause audit (7.7) | Which causes ever decide differently from the cutoff, and how many misses sit behind a zero exposure where no dial reaches. |
| Redesign test (7.8) | Whether a re-ranking of the same inputs beats the cutoff on seeds it was not fitted on. The ceiling for any threshold change. |

What moves when a dial moves, on the stress population:

| Change | Effect |
|---|---|
| Lower `max_actionable_hops` | More misses from unlabelled relay wallets; at 2 the stress gate fails, because the definition counts exposure up to 3 transfers away as proximate |
| Raise `max_actionable_hops`, or stop clearing on distance alone | Fewer hop-limit misses; closes the gap to the naive cutoff at the price of more review volume. Section 7.6 reports this setting on all six seeds: at the trace horizon the rule set's misses come level with the cutoff's |
| Raise `dilution_floor` | More misses from understated value share; far enough and the stress gate fails |
| Raise `deminimis_fraction` | Same direction; the stress gate fails once it passes the definition's material share |

The stress population's error rates (`P_*` in `stress_population.py`) are assumptions.
Replace them with rates measured by sampling your own attribution feed before reading
stress recall as anything more than a sensitivity test. The materiality definition
(`MATERIAL_SHARE`, `PROXIMATE_HOPS`) is a policy statement: change it because policy
changed and record why. Do not loosen it to make a threshold change pass the gate.

## Tuning seeds and held-out seeds

A threshold tuned against the stress population can be fitted to it. The harness
fixes the discipline in code:

| Seeds | Role | Rule |
|---|---|---|
| 42, 43, 44 (`TUNING_SEEDS`) | Tune here | The only seeds to look at while choosing a value |
| 45, 46, 47 (`HELD_OUT_SEEDS`) | Report here | Do not look until the value is fixed; report the result whichever way it falls |

1. Choose the change on the tuning rows of section 7.6 only.
2. Fix it, then read the held-out rows once. A change that wins on the tuning seeds
   and not on the held-out seeds was fitted to noise and is rejected.
3. Record both rows in the change log.

The held-out seeds come from the same generator, so passing them shows a change is
not a seed artefact. It does not show the change would hold under a different latent
model, materiality definition or set of error rates.

**What tuning cannot do.** The redesign test (7.8) re-ranks the engine's own inputs
with ground-truth labels and still does not beat the bare cutoff on serious-labelled
addresses. No setting of `scorer.Config` will do better than that ceiling. Do not
expect a threshold change to make the rule set beat the cutoff, and do not describe
the named causes as an accuracy gain.

**The one lever that moves the head-to-head is policy.** Lowering the severities of
the grey categories in `CATEGORY_SEVERITY`, or raising the floor for them, sends
fewer grey-labelled addresses to a human, and the stress population scores that as a
win because it defines only serious sources as truly tainted. That is a decision
about what your programme treats as risk. Make it as a policy decision, record it as
one, and do not cite the stress head-to-head as the reason.

## The vendor dependency

This engine consumes exposure features that, in production, come from a
chain-analytics vendor (Chainalysis / TRM / Elliptic). That vendor's **cluster
attribution** — which address belongs to which entity/category — has its own error
rate. A mis-labeled cluster (e.g., a benign service labeled as a mixer, or vice
versa) propagates directly into this engine's disposition. **Validate the vendor
feed** as part of the model: sample its attributions, track its confidence, and
consider routing low-confidence attributions to ANALYST_REVIEW regardless of the
computed exposure.

The stress population puts numbers on this dependency at assumed error rates. In the
committed seed-42 run a mislabelled source category is the largest single cause of
misses, about half of them (section 7.2 of `evidence/VALIDATION-REPORT.md`), and no
dial in `scorer.Config` reaches it. The same holds for a spurious commingling flag.

## Procedure

1. Assemble a labelled sample of historical address dispositions (analyst outcome +
   the exposure features at the time). This is the ground truth.
2. Run the scorer and read the threshold sweep. Find where recall on genuinely
   high-risk addresses first drops below 1.0 — the hard ceiling.
3. Pick the operating point holding recall at the floor while maximising the
   named-cause clear rate. Keep the mid-severity ambiguous band open.
4. Set `CATEGORY_SEVERITY` and `hop_decay` from your taxonomy and policy; review the
   sanctioned/mixer/darknet severities against current designations.
5. Re-run `run_validation.py` after any change. A change that breaches the
   constructed-population recall floor or the stress structural gate is rejected.
6. Read the stress section before and after: misses, misses by cause, review volume,
   and the comparison with the naive cutoff. A change that lowers volume by adding
   stress misses needs an explicit rationale.
7. Record the change, old/new values, the labelled-sample result, the stress figures
   before and after, and the rationale.

## What not to do

- Do not raise `dilution_floor` or `deminimis_fraction` to cut volume without
  re-running the gate — that is how proximate, material exposure gets wrongly cleared.
- Do not auto-clear on the risk score alone; closure requires a named cause.
- Do not trust the vendor's category labels blindly — a mis-attribution there becomes
  a false negative here.
- Do not quote the constructed population's zero misses as evidence the thresholds
  are right. That population is built around them.
- Do not tune the stress population's error rates or materiality definition to
  improve the stress figures. They describe the world being tested, not the engine.
- Do not tune on the held-out seeds, and do not report a tuned value without them.
- Do not present the named causes as improving recall or review volume over an
  exposure cutoff. They state why a decision was made. The evidence pack measures the
  head-to-head and it does not favour them.
