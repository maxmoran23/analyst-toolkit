# Tuning — calibrating the red-flag inventory engine

The defaults put the zero-false-merge property ahead of automatic merging. That is the
right order for an inventory, and it has a visible cost: most genuine variants reach a
reviewer. Calibrate against labelled pairs from your own publications before relying on
any setting, including the defaults.

> **In plain terms:** Out of the box the engine merges two sentences only when they are
> the same sentence after trivial differences are removed, and asks a person about
> everything else. You can make it ask less often in two safe ways: teach it synonyms
> that are true in your material, and move the line between "ask a person" and "treat as
> new". You can also loosen the merge rule itself. The validation shows what that does:
> every looser rule tested merged different red flags.

## The dials

`MatcherConfig` in [`engine.py`](engine.py):

| Dial | Default | Effect |
|---|---|---|
| `residual_budget` | 0 | Unmatched terms tolerated on each side of a merge. Above 0 it has an effect only with `require_order_agreement` off, and one tolerated term is enough to merge "above the threshold" into "below the threshold". Leave at 0. |
| `require_order_agreement` | on | Requires the same terms and numbers in the same order. Off, a reversed direction or reversed roles merges. Leave on. |
| `require_numeric_agreement` | on | Requires identical numbers. Off, 10,000 merges with 1,000. Leave on. |
| `merge_threshold` | 0.80 | Similarity floor for a merge. With the three guards above at their defaults a qualifying pair scores 1.0, so this dial matters only if a guard is loosened. |
| `review_threshold` | 0.45 | At or above: `REVIEW` with the closest entry named. Below: `NEW`. Lower sends more true variants to review instead of `NEW` and more novel candidates with them. Does not affect merges. |
| `max_generic_residue` | 3 | Unmatched scaffolding words tolerated per side. |
| `min_shared_terms` | 3 | Minimum shared terms for a merge. |
| `top_k` | 5 | Recorded comparisons per candidate. |

The lexicon, also in `engine.py`:

| Table | Role | Risk when changed |
|---|---|---|
| `_SYNONYM_GROUPS`, `_PHRASES` | Words and phrases treated as one term. The main lever for automatic merging. | A pair that is not a true synonym in your material merges two red flags. *Beneficiary* and *originator* are opposites; *customer* and *employee* are different actors. |
| `_GENERIC_WORDS` | Scaffolding that may be left unmatched in a merge. | A word that carries meaning in your material would be ignored. |
| `_DROP` | Words removed before comparison. | Never add a preposition, a negation, a quantity word or *must*, *shall*, *should*. |
| `_FOLD` | Function words that say the same thing. | Folding *before* with *after*, or *from* with *to*, hides a reversal. |

## Production steps

1. **Assemble labelled pairs.** From your own inventory and publications, collect pairs
   a senior analyst has labelled "same red flag" or "different red flag". Include the
   hard negatives on purpose: pairs that differ by one word, one number, one direction.
   A few hundred of each is a workable start; the bound on a zero tightens only with
   more hard negatives.
2. **Measure the defaults.** Run `reconcile` and count false merges among the
   "different" pairs and automatic merges among the "same" pairs. A false merge at the
   defaults means a lexicon entry is wrong for your material. Find it in the proposal's
   evidence and remove it.
3. **Extend the synonym table, one group at a time.** For each group added, re-run on
   the labelled pairs. Keep it only if the false-merge count stays at zero. Record who
   added it and why; a synonym table is a model change.
4. **Set the review threshold from workload.** Use the sweep in the evidence pack as a
   guide and your own pairs as the measure: choose the point where reviewers see the
   variants you would otherwise duplicate without drowning in unrelated candidates.
5. **Decide the review procedure for `NEW`.** The measured share of true variants
   proposed as `NEW` is the rate at which an inventory grows duplicates if `NEW`
   proposals are accepted unread.
6. **Re-run the validation gate** on the calibrated configuration, and keep the
   labelled pairs as a regression set.
7. **Monitor in use** as described in [`METHODOLOGY.md`](METHODOLOGY.md) section 8: a
   rejected `VARIANT` is the signal that matters most.

## What not to do

- Do not merge on a similarity score to raise the automatic-merge rate. The sweep shows
  hundreds of false merges at every threshold tested, including 0.95.
- Do not relax quote verification to tolerate "minor" edits. An extractor that edits
  quotes should be fixed, not accommodated.
- Do not add a synonym group because it raised the merge rate on the synthetic
  population. That population measures the rule, not your vocabulary.
- Do not let a pipeline write the approval record. The reviewer field is refused when
  it is a placeholder, and no check in the engine can tell a person from a service
  account that has been given a person's name.
- Do not treat `UNCHANGED` in horizon mode as tunable. It is an equality test so that
  it cannot be loosened into missing a change.
