# Validation Report — Red-Flag Inventory

> ILLUSTRATIVE / SYNTHETIC. Every publication, issuer, quote, red flag and regulatory item in this run is generated. The numbers describe the engine on this population. They are not a claim about any real publication or about live performance.

**Run:** seed `42` · 600 inventory entries · 3,600 candidates · 800 regulatory matters x 3 scans · git `ab15330` · 2026-12-24 07:30 UTC

**Headline:** 0 false merges among 2,174 candidates whose latent concept is not in the inventory; 0 of 270 unverifiable quotes accepted; 12 of 12 structural gates passed. The price of that safety is stated in section 7: 204 of 861 true variants were merged automatically, 530 went to review and 127 were proposed as new entries.

## 1. Methodology summary

The engine does four things. It checks that each candidate's quote appears verbatim in the source text it cites, normalizing only whitespace and typographic quote marks. It classifies each verified candidate against the inventory as DUPLICATE (this source and quote are already recorded), VARIANT (same canonical form as a recorded wording: the same terms and numbers in the same order, after inflection, a general synonym table and scaffolding words are removed), REVIEW (similar, not the same form) or NEW. It emits proposals and changes the inventory only when an approval record from a named reviewer is applied. It appends every run and approval to a hash-chained log. A second mode applies the same matcher to regulatory-development items and carries NEW, UPDATED, UNCHANGED, REVIEW and NOT_SEEN between scans.

The validation question is whether the matcher ever merges two different red flags. The ground truth is therefore not the engine's rule. It is a latent concept (typology, actor, behaviour, qualifier, parameter) held by the generator, which renders each concept through a paraphrase layer it owns and never imports the engine. Whether two texts are the same red flag is decided by the latent concept alone. Full method: [METHODOLOGY.md](../METHODOLOGY.md).

## 2. Population construction

600 inventory entries, each one latent concept. 3,600 candidates: 2,174 whose concept is not in the inventory, 1,156 whose concept is (295 re-extractions of a recorded source and 861 variants), and 270 carrying a quote that is not a verbatim extract of its source text.

Novel candidates are weighted toward the cases a similarity matcher gets wrong: the same sentence with one decisive word swapped (structured against unstructured, incoming against outgoing), the same sentence with its direction or roles reversed, one threshold changed, a qualifying clause added or removed, a different red flag in the same typology, and a new concept that shares most of its vocabulary with an existing entry. Known candidates range from a verbatim quote in a new publication to a full re-rendering with different synonyms, clause order and surrounding context.

Independence check. The generator's paraphrase layer contains 318 pairs of alternative surfaces for one slot value. The engine's lexicon reduces 18 of them (5.7%) to one canonical form. The matcher was not built from the generator's vocabulary, and the cost of that shows in section 7.

| slot | pairs | reduced to one form | coverage |
| --- | --- | --- | --- |
| actor | 42 | 9 | 0.214286 |
| behavior | 156 | 8 | 0.051282 |
| param | 33 | 0 | 0.0 |
| qualifier | 87 | 1 | 0.011494 |

Horizon population: 800 regulatory matters in the first scan, then two further scans (762 and 860 items) in which each matter is unchanged verbatim, unchanged but re-worded, materially changed (stage, key date, amount or threshold, must against may, frequency, scope, or an added obligation) or absent, plus new matters and near-twin matters from the same authority on the same topic.

## 3. Operating point

Positive class: candidate red flags whose latent concept is not in the inventory (each must stay out of every existing entry). A positive is detected when the engine keeps it out of every existing entry (NEW or REVIEW). A false negative is a false merge.

| | kept separate (NEW or REVIEW) | merged (DUPLICATE or VARIANT) |
| --- | --- | --- |
| latent concept not in inventory | 2,174 | 0 |
| latent concept in inventory | 657 | 499 |

Recall on the positive class 1.0000. Specificity 0.4317: that is the share of known red flags merged without a reviewer, and it is low by design.

Against a naive baseline (exact match on the normalized string, no quote check, no review queue):

| measure | engine | baseline |
| --- | --- | --- |
| false merges | 0 | 0 |
| unverifiable quotes accepted | 0 | 270 |
| known red flags merged to the right entry | 499 | 458 |
| known red flags proposed as NEW entries | 127 | 698 |
| known red flags routed to review | 530 | 0 |

The engine merges 41 more known red flags than exact matching. Its advantage is elsewhere: it rejects every unverifiable quote the baseline would pass, and of the known red flags it does not merge it sends 530 to a reviewer with a candidate entry named (the right entry in 89.2% of cases) instead of proposing them as new entries.

## 4. Per-category results

| category | description | n | DUPLICATE | VARIANT | REVIEW | NEW | REJECTED_QUOTE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| novel_plain | new concept, unrelated wording | 528 | 0 | 0 | 198 | 330 | 0 |
| novel_same_typology | same typology, different red flag | 280 | 0 | 0 | 116 | 164 | 0 |
| novel_decisive_word | one decisive word changed | 340 | 0 | 0 | 340 | 0 | 0 |
| novel_role_reversal | direction or roles reversed | 133 | 0 | 0 | 133 | 0 | 0 |
| novel_decisive_threshold | one threshold changed | 310 | 0 | 0 | 310 | 0 | 0 |
| novel_shared_vocabulary | new concept sharing most vocabulary | 362 | 0 | 0 | 329 | 33 | 0 |
| novel_clause_changed | qualifying clause added or removed | 221 | 0 | 0 | 221 | 0 | 0 |
| duplicate_exact | same source, same quote | 168 | 168 | 0 | 0 | 0 | 0 |
| duplicate_reflowed | same source, same quote, re-flowed or re-typed | 127 | 127 | 0 | 0 | 0 | 0 |
| variant_verbatim_new_source | same wording, new source | 163 | 0 | 163 | 0 | 0 | 0 |
| variant_reordered | same concept, clauses reordered | 170 | 0 | 29 | 141 | 0 | 0 |
| variant_synonym | same concept, synonyms substituted | 227 | 0 | 12 | 166 | 49 | 0 |
| variant_amount | same concept, threshold clause re-phrased | 102 | 0 | 0 | 102 | 0 | 0 |
| variant_context | same concept, different surrounding context | 78 | 0 | 0 | 77 | 1 | 0 |
| variant_full | same concept, fully re-rendered | 121 | 0 | 0 | 44 | 77 | 0 |
| unverifiable: absent | quote not in the source | 43 | 0 | 0 | 0 | 0 | 43 |
| unverifiable: altered_number | quote not in the source | 24 | 0 | 0 | 0 | 0 | 24 |
| unverifiable: altered_word | quote not in the source | 70 | 0 | 0 | 0 | 0 | 70 |
| unverifiable: dropped_word | quote not in the source | 40 | 0 | 0 | 0 | 0 | 40 |
| unverifiable: paraphrased | quote not in the source | 41 | 0 | 0 | 0 | 0 | 41 |
| unverifiable: truncated_rejoined | quote not in the source | 52 | 0 | 0 | 0 | 0 | 52 |

Horizon mode, scans after the first, by latent fate of the item:

| fate | n | UNCHANGED | UPDATED | REVIEW | NEW |
| --- | --- | --- | --- | --- | --- |
| unchanged_verbatim | 522 | 487 | 35 | 0 | 0 |
| unchanged_reworded | 222 | 0 | 162 | 58 | 2 |
| material | 675 | 0 | 509 | 165 | 1 |
| new | 122 | 0 | 0 | 73 | 49 |
| new_twin | 81 | 0 | 0 | 55 | 26 |

Materially changed items by the kind of change:

| change | n | UNCHANGED | UPDATED | REVIEW | NEW |
| --- | --- | --- | --- | --- | --- |
| date | 94 | 0 | 67 | 27 | 0 |
| frequency | 135 | 0 | 97 | 38 | 0 |
| modal | 112 | 0 | 84 | 28 | 0 |
| number | 78 | 0 | 55 | 23 | 0 |
| obligation_added | 75 | 0 | 57 | 17 | 1 |
| scope_word | 101 | 0 | 77 | 24 | 0 |
| stage | 80 | 0 | 72 | 8 | 0 |

## 5. Threshold sweep

Each row re-decides every proposal from the comparisons the run recorded (the strongest five recorded wordings per candidate) under a different merge rule. The deployed rule is the first row. Candidates suppressed as repeats within the intake are not proposals and are not re-decided, so a count in the first row can be lower than the operating-point count in section 3 by those candidates.

**Merge rule, guards removed one at a time**

| setting | false merges | wrong-entry merges | variants merged | variant merge rate | known to review | known to NEW | novel to review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| deployed: same canonical form | 0 | 0 | 203 | 23.6% | 530 | 127 | 1,636 |
| order guard off (same terms and numbers, any order) | 132 | 0 | 279 | 32.4% | 454 | 127 | 1,504 |
| order guard off, 1 unmatched term per side | 466 | 1 | 340 | 39.5% | 392 | 127 | 1,170 |
| order guard off, 2 unmatched terms per side | 524 | 1 | 382 | 44.4% | 350 | 127 | 1,112 |
| order and number guards off | 379 | 0 | 283 | 32.9% | 450 | 127 | 1,257 |

**Similarity score alone, no guards**

| setting | false merges | wrong-entry merges | variants merged | variant merge rate | known to review | known to NEW | novel to review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| merge at score >= 0.95, no guards | 405 | 0 | 300 | 34.9% | 433 | 127 | 1,231 |
| merge at score >= 0.90, no guards | 528 | 1 | 333 | 38.7% | 399 | 127 | 1,108 |
| merge at score >= 0.85, no guards | 744 | 2 | 370 | 43.0% | 361 | 127 | 892 |
| merge at score >= 0.80, no guards | 926 | 3 | 404 | 47.0% | 326 | 127 | 710 |
| merge at score >= 0.70, no guards | 1,119 | 5 | 511 | 59.4% | 217 | 127 | 517 |
| merge at score >= 0.60, no guards | 1,190 | 9 | 577 | 67.1% | 147 | 127 | 446 |
| merge at score >= 0.50, no guards | 1,229 | 29 | 561 | 65.2% | 143 | 127 | 407 |

**Review threshold (merge rule as deployed)**

| setting | false merges | wrong-entry merges | variants merged | variant merge rate | known to review | known to NEW | novel to review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| review at score >= 0.30 | 0 | 0 | 203 | 23.6% | 634 | 23 | 2,126 |
| review at score >= 0.40 | 0 | 0 | 203 | 23.6% | 573 | 84 | 1,840 |
| review at score >= 0.45 | 0 | 0 | 203 | 23.6% | 530 | 127 | 1,636 |
| review at score >= 0.50 | 0 | 0 | 203 | 23.6% | 485 | 172 | 1,468 |
| review at score >= 0.60 | 0 | 0 | 203 | 23.6% | 410 | 247 | 1,271 |
| review at score >= 0.70 | 0 | 0 | 203 | 23.6% | 328 | 329 | 1,146 |

No looser merge rule in the sweep merged more variants without also merging different red flags.
The review threshold moves known red flags between the review queue and NEW proposals, and moves novel candidates the other way. It does not affect merges.

Horizon mode, alternative rules for calling a linked item UNCHANGED:

| rule | material changes reported UNCHANGED | re-worded items suppressed |
| --- | --- | --- |
| deployed: equal text and fields | 0 | 0 |
| fields equal and term similarity >= 1.00 | 3 | 0 |
| fields equal and term similarity >= 0.95 | 104 | 1 |
| fields equal and term similarity >= 0.90 | 241 | 9 |
| fields equal and term similarity >= 0.85 | 295 | 14 |
| fields equal and term similarity >= 0.80 | 304 | 28 |
| fields equal and term similarity >= 0.70 | 342 | 95 |

## 6. False-negative safety

**Statistical bound.** 0 misses were observed among 2,174 labelled candidates whose latent concept is not in the inventory. Observing zero failures is not a guarantee of a zero failure rate: the exact one-sided 95% Clopper-Pearson upper bound on the miss rate is **0.1377%** (recall at least **99.8623%**) *on this synthetic population*. The bound is a property of the sample size, not a promise about live data — it tightens only by testing more true cases.

Structural gates. Any failure makes the harness exit non-zero and no evidence is written.

| gate | claim | exposures | failures | 95% upper bound | result |
| --- | --- | --- | --- | --- | --- |
| G1 | No candidate with a latent concept outside the inventory is classified DUPLICATE or VARIANT | 2,174 | 0 | 0.1377% | PASS |
| G2 | No known candidate is merged into an entry other than its own | 499 | 0 | 0.5985% | PASS |
| G3 | No altered, stitched, paraphrased or absent quote is accepted | 270 | 0 | 1.1034% | PASS |
| G4 | No genuine verbatim quote is rejected | 3,330 | 0 | 0.0899% | PASS |
| G5 | Without an approval record the inventory is byte-identical after a run (memory and file) | 5 | 0 | 45.0720% | PASS |
| G6 | The same intake a second time yields zero new proposals (before and after approval) | 3,023 | 0 | 0.0990% | PASS |
| G7 | Unnamed, stale, mismatched and unsupported approvals are refused and change nothing | 13 | 0 | 20.5817% | PASS |
| G8 | The run log chain verifies, detects tampering and accounts for every inventory change | 10 | 0 | 25.8866% | PASS |
| G9 | Horizon: a materially changed item is never reported UNCHANGED | 675 | 0 | 0.4428% | PASS |
| G10 | Horizon: no item is linked to a matter of a different latent matter | 1,193 | 0 | 0.2508% | PASS |
| G11 | Horizon: status counts conserve across scans and a repeated scan reports no change | 5 | 0 | 45.0720% | PASS |
| G12 | Multi-seed: G1-G4, G9, G10 and horizon conservation hold on every seed | 3 | 0 | 63.1597% | PASS |

The bound column is the exact one-sided 95% Clopper-Pearson upper limit on the failure rate given zero failures in that many exposures. For G5, G7, G8 and G11 the exposures are a short list of distinct checks, so the bound is wide and the claim is structural: the property holds by construction of the code path and the checks confirm it was exercised.

Approval and log detail. First run: 3,023 proposals. Second run of the same intake: 0. A reviewer decided all of them (704 ACCEPT, 657 ATTACH, 1,314 CREATE, 348 REJECT) and the inventory moved to version 2 with 1,815 entries and 2,675 sources added, every one traceable to a logged proposal and decision. The same intake after that approval: 0 proposals. File-level check on 400 candidates: inventory file SHA-256 identical across two reconciliations and an approval written to a separate file; 3 log entries, chain verified.

| refused approval | refused, inventory unchanged |
| --- | --- |
| blank reviewer | yes |
| placeholder reviewer 'system' | yes |
| placeholder reviewer 'auto' | yes |
| approval for another run | yes |
| approval bound to another inventory hash | yes |
| approval replayed after the inventory changed | yes |
| decision on an unknown proposal | yes |
| ATTACH to a flag that does not exist | yes |
| one proposal decided twice | yes |
| unknown decision verb | yes |
| malformed decision date | yes |
| no decisions | yes |
| ACCEPT on a REVIEW proposal | yes |

| log tamper | detected |
| --- | --- |
| approval entry edited | yes |
| entry removed | yes |
| entries reordered | yes |
| proposal counts edited | yes |

Multi-seed stability, 3 seeds (42, 43, 44), same sizes:

| seed | novel | false merges | wrong-entry merges | bad quotes accepted | variant merge rate | known to NEW | novel to review | horizon material | reported UNCHANGED | false links |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 42 | 2,174 | 0 | 0 | 0 | 23.7% | 11.0% | 75.8% | 675 | 0 | 0 |
| 43 | 2,173 | 0 | 0 | 0 | 25.2% | 11.8% | 74.0% | 653 | 0 | 0 |
| 44 | 2,184 | 0 | 0 | 0 | 24.2% | 13.2% | 75.9% | 665 | 0 | 0 |

Pooled across seeds: 0 false merges in 6,531 novel candidates (95% upper bound 0.0459%); 0 silent changes in 1,993 materially changed horizon items (95% upper bound 0.1502%). Each seed is an independent draw from the same generator, so pooling tightens the bound for this generator and says nothing more about live data.

## 7. Volume funnel

| stage | count |
| --- | --- |
| candidates read | 3,600 |
| quote not found verbatim: rejected | 270 |
| already recorded from this source: DUPLICATE, no action | 295 |
| repeated within the intake: suppressed | 12 |
| proposed VARIANT (attach source to an existing entry) | 203 |
| proposed REVIEW (reviewer decides, candidate entry named) | 2,166 |
| proposed NEW (new entry) | 654 |

Reviewer workload and inventory bloat, measured against the latent truth:

| measure | count | of | share |
| --- | --- | --- | --- |
| re-extractions recognised as DUPLICATE | 295 | 295 | 100.0% |
| true variants merged automatically | 204 | 861 | 23.7% |
| true variants sent to REVIEW (workload) | 530 | 861 | 61.6% |
| true variants proposed as NEW (bloat if accepted unread) | 127 | 861 | 14.8% |
| REVIEW proposals for known flags naming the right entry | 473 | 530 | 89.2% |
| novel candidates sent to REVIEW (workload) | 1,647 | 2,174 | 75.8% |
| all REVIEW proposals, share of verified candidates | 2,177 | 3,330 | 65.4% |

Horizon funnel. A recurring scan should report only what changed:

| scan | items | NEW | UPDATED | REVIEW | UNCHANGED | NOT_SEEN (carried) | reported to reader |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-03-02 | 800 | 800 | 0 | 0 | 0 | 0 | 800 |
| 2026-04-09 | 762 | 36 | 317 | 164 | 245 | 238 | 517 |
| 2026-05-16 | 860 | 42 | 389 | 187 | 242 | 369 | 618 |

487 of 522 unchanged items were carried forward silently; the other 35 had been absent from the previous scan and were reported as UPDATED with class REAPPEARED. 222 of 222 re-worded but substantively unchanged items were reported: the engine does not decide that a re-wording is immaterial. Of 675 materially changed items, 509 were linked and reported UPDATED and 166 could not be linked with certainty and were reported as REVIEW or NEW; none was reported UNCHANGED, and none was given the change class WORDING, the label for a difference confined to surface form.

Change classes on UPDATED items, by latent fate:

| fate | change classes |
| --- | --- |
| material | 403 CONTENT, 58 FIELD, 45 FIELD+CONTENT, 3 REAPPEARED |
| unchanged_reworded | 162 CONTENT |
| unchanged_verbatim | 35 REAPPEARED |

## 8. Limitations

- The population is synthetic. Its sentences come from a slot grammar with a few hundred surface forms. Real advisories are longer, less regular and state one indicator across several sentences. Zero false merges here is evidence about the merge rule on this grammar, not a measured rate on real publications.
- The zero is bounded, not proven. The bound in section 6 is set by the number of novel candidates tested and tightens only with more of them.
- The merge rule is deliberately narrow. Most true variants go to a reviewer or are proposed as new entries. A team that accepts NEW proposals without reading them will grow duplicate entries at the rate shown in section 7.
- Canonical form depends on a hand-built lexicon (inflection rules, a synonym table, a list of scaffolding words and dropped function words). A synonym pair that is wrong for a team's domain would merge two different red flags. Every lexicon change must be re-validated on that team's own labelled pairs before use.
- The engine reads English text. It does not read tables, footnotes, images or other languages, and it does not extract candidates: extraction happens upstream, by a person or a model, and the engine verifies only that what was extracted is really in the source text supplied.
- Quote verification proves the quote is in the supplied source text. It does not prove the source text is the publication it claims to be, that the quote is the right passage, or that it is in context.
- The approval check establishes that a named reviewer is recorded and that the approval is bound to one run and one inventory hash. It does not authenticate that person. Identity and segregation of duties belong to the system the engine is deployed in.
- The hash chain detects edits to the log. It does not prevent someone with write access from replacing the whole log; retention and write protection are deployment controls.
- Horizon mode links items by authority and reference, then by exact text. An authority that re-issues a matter with a new reference and new wording is reported as REVIEW or NEW, not UPDATED. A change confined to a document the summary does not reflect is invisible to it.

## 9. Reproduction

```bash
cd frameworks/red-flag-inventory
python3 run_validation.py --seed 42 --entries 600 --candidates 3600 --matters 800 --trials 3
```

The run is deterministic for a given seed and sizes: `metrics.json` is byte-identical across runs apart from the provenance fields in `manifest` (timestamp, git state, environment, wall clock). `python3 run_validation.py --negative-control` runs the same harness with a similarity-only matcher and must exit non-zero.
