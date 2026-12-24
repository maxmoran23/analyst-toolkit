# Validation Report — On-Chain KYT Address-Risk Framework

> ILLUSTRATIVE / SYNTHETIC. Figures are produced by running the reference scorer over two seeded, fully synthetic populations whose exposure features are derived by the real `_lib/graph` taint propagation. No real address is represented. Numbers are emitted by `run_validation.py`, not authored.

**Run:** seed `42` · 50,000 addresses · git `ece584d` · 2026-12-24 11:19 UTC

**Headline:** recall on high-risk addresses **1.0000** (false negatives: **0**), false-positive reduction **87.9%**, human review volume cut by **82.5%** (50,000 addresses → 8,741 to a human).

**Read the headline with its scope.** It describes the constructed population, whose groups were built to match the engine's own clear causes. It shows the rules are implemented as written. It does not show they hold on cases that were not designed around them (section 9).

**Stress population (section 7):** 20,000 addresses with ground truth from a latent flow model and features from an error-prone attribution layer. The engine missed **96** of **1,611** truly tainted addresses — recall **0.9404**, exact one-sided 95% upper bound on the miss rate **7.02%** — and sent 2,827 to a human. Every miss traces to an injected observation error. **The rule set does not beat the naive cutoff on this population.** It misses more truly tainted addresses and sends more addresses to a human (96 against 83 misses; 2,827 against 2,777 addresses to a human).

**Six seeds (section 7.6):** the rule set had fewer misses than the cutoff on **0 of 6** seeds, including 0 of the 3 held out of the redesign attempt. A redesign was attempted and no rule was changed (section 7.8). The named causes give a reason and a cause code for every disposition. This report does not claim they improve recall or review volume over a bare exposure cutoff.

## 1. Methodology summary
Each flagged address is dispositioned AUTO_CLEAR / ANALYST_REVIEW / ESCALATE from its strongest tainted-path exposure to an illicit entity (severity, hop distance with decay, traceable value share, and whether a commingling intermediary breaks the trail). Auto-clears only on a named cause; never auto-clears material, proximate, unbroken exposure to a serious category. Full spec: `METHODOLOGY.md`.

The engine is validated on two populations with different jobs. The constructed population (sections 2 to 6 and 8) is an implementation test gated at zero misses. The stress population (section 7) is built independently of the rules, reports misses caused by wrong inputs, and is gated on those misses being attributable to the wrong inputs rather than to the rules.

## 2. Synthetic-population construction
**Constructed population.** 50,000 addresses; ~6% genuinely high-risk. Each address's exposure features are computed by `_lib/graph` over a constructed subgraph (seed, optional commingling breaker, intermediates). False positives span benign-category, broken-intermediary, de-minimis, diluted-distant, and a mid-severity ambiguous residual that is left open by design. Each group is generated to land on one disposition outcome, so ground truth here is the group label.

**Stress population.** 20,000 addresses whose ground truth comes from a latent flow model and whose features carry injected attribution error. Construction, definition of truly tainted, and results are in section 7.

## 3. Operating-point results
Constructed population.

- **Recall (high-risk retained): 1.0000** — **false negatives: 0**
- False-positive reduction (specificity): 0.8789
- Precision of the retained queue: 0.3495
- Confusion — TP 3,055 · FP 5,686 · TN 41,259 · FN 0

| Disposition | Count | Share |
| --- | --- | --- |
| AUTO_CLEAR | 41,259 | 82.5% |
| ANALYST_REVIEW | 6,922 | 13.8% |
| ESCALATE | 1,819 | 3.6% |

Analyst-review priority — HIGH 5,878 · MEDIUM 1,044 · LOW 0.

## 4. Per-category false-positive clear rate
Constructed population. The `ambiguous_residual` band (mid-severity, moderate exposure) is deliberately NOT auto-cleared — it goes to a human. The other categories clear on a named, provable cause. Each of those categories was generated to satisfy the cause that clears it, so a 1.0 clear rate confirms the implementation and nothing more.

| fp_category | count | auto_cleared | clear_rate |
| --- | --- | --- | --- |
| benign_category | 13071 | 13071 | 1.0 |
| broken_intermediary | 9361 | 9361 | 1.0 |
| de_minimis | 8384 | 8384 | 1.0 |
| diluted_distant | 10443 | 10443 | 1.0 |
| ambiguous_residual | 5686 | 0 | 0.0 |

## 5. Threshold-sensitivity analysis
Constructed population. A naive policy auto-clearing on the risk score `<= T`, for comparison with the deployed policy, which clears only on a named cause.

| threshold | fp_cleared | fp_clear_rate | fn_leaked | recall |
| --- | --- | --- | --- | --- |
| 0.0 | 22432 | 0.4778 | 0 | 1.0 |
| 0.02 | 40153 | 0.8553 | 0 | 1.0 |
| 0.04 | 41259 | 0.8789 | 0 | 1.0 |
| 0.06 | 41259 | 0.8789 | 3 | 0.999 |
| 0.1 | 41259 | 0.8789 | 308 | 0.8992 |
| 0.15 | 44202 | 0.9416 | 625 | 0.7954 |
| 0.2 | 46945 | 1.0 | 894 | 0.7074 |
| 0.3 | 46945 | 1.0 | 1236 | 0.5954 |
| 0.4 | 46945 | 1.0 | 1908 | 0.3755 |
| 0.6 | 46945 | 1.0 | 2645 | 0.1342 |

A bare cutoff that clears every address with exposure under 0.04 clears 41,259 false positives (87.89%) and leaks 0 high-risk addresses on this population. The rule set clears 41,259 and leaks 0. The two make the same clear-or-keep decision on 50,000 of 50,000 addresses.

**This population cannot tell the rule set apart from that cutoff.** The table shows a threshold leaking only once it rises past the cutoff; below that point the named causes add no measurable recall or volume benefit here. Section 7.4 repeats the comparison on a population that was not built around the rules.

## 6. False-negative safety argument
Constructed population. The stress population has its own bound and its own gate in section 7.

**Statistical bound.** 0 misses were observed among 3,055 labelled truly tainted addresses. Observing zero failures is not a guarantee of a zero failure rate: the exact one-sided 95% Clopper-Pearson upper bound on the miss rate is **0.0980%** (recall at least **99.9020%**) *on this synthetic population*. The bound is a property of the sample size, not a promise about live data — it tightens only by testing more true cases.

1. Of 3,055 genuinely high-risk addresses, **0 were auto-cleared** — recall 1.0000.
2. Safety is structural: material, proximate, unbroken exposure to a serious category cannot satisfy any clear cause — it is not benign, not broken by an intermediary, not de-minimis, and not diluted/distant.
3. Enforced as a build gate — `run_validation.py` exits non-zero if any high-risk address is auto-cleared.
4. The high-risk addresses here were generated inside the region no clear cause reaches, so this result confirms the rules behave as specified. Section 7 tests the same claim against a ground truth that does not come from the rules.

## 7. Stress population — latent truth, error-prone attribution
Sections 2 to 6 report a population whose groups were built to match the engine's own clear causes. This section reports a second population built independently of them by `stress_population.py`, which does not import the engine and holds none of its thresholds. 20,000 addresses, stress seed `1000045` (run seed + 1,000,003).

**Latent truth.** What actually happened to each address is simulated first: one source entity with a true category, 0-3 relay wallets the entity itself controls, 1-6 transfers each carrying a share of the receiving wallet's inflow, and a commingling service on 30% of paths with 2+ transfers. Ground truth is read from that record and nothing else. An address is **truly tainted** when a serious illicit source supplies at least **25%** of its inflow, at most **3** transfers away, with no commingling service on the path. That materiality definition is a stated choice in `stress_population.py`, not a regulatory constant.

**Observed features.** The engine never sees the latent record. It sees what an attribution layer would report, pushed through the same `_lib/graph` propagation as the constructed population, with the errors below injected independently of the truth class. A feed that publishes no hop distance cannot have distance decay applied to it, so those addresses carry severity x value share with a null distance. The rates are assumptions chosen to exercise each failure mode. They are not measured vendor error rates.

| Injected observation error | What goes wrong | Assumed rate | Addresses | Truly tainted |
| --- | --- | --- | --- | --- |
| `unlabelled_intermediary` | relay wallets the source entity controls are not attributed to it, so the observed distance is too long | 30% of paths that have relay wallets | 2,370 | 219 |
| `category_mislabel` | the source cluster carries the wrong category label, or none | 6% of addresses | 1,213 | 84 |
| `commingling_flag_missing` | a real commingling service on the path is not flagged | 10% of paths with a real commingling service | 468 | 0 |
| `commingling_flag_spurious` | an ordinary intermediary is flagged as a commingling service | 3% of paths of 2+ transfers with no real service | 339 | 15 |
| `value_share_noise` | ordinary estimation noise on the traced value share | every address not partially traced; share multiplied by 0.75-1.25 | 18,366 | 1,491 |
| `value_share_partial_trace` | only part of the value that moved is traced | 8% of addresses; share multiplied by 0.05-0.6 | 1,634 | 120 |
| `distance_unpublished` | the feed carries no numeric hop distance | 10% of addresses | 1,964 | 163 |

### 7.1 Result on observed features
- Truly tainted addresses: **1,611** of 20,000 (8.1%)
- Missed (auto-cleared on observed features): **96** — recall **0.9404**
- To a human: 2,827 (14.1%); 53.6 truly tainted per 100 reviewed

**Statistical bound.** 96 misses were observed among 1,611 truly tainted addresses (observed miss rate 5.96%). The exact one-sided 95% Clopper-Pearson upper bound on the miss rate is **7.0214%** (recall at least **92.9786%**) *on this synthetic population, under the assumed error rates*. The bound reflects sample size only. It says nothing about whether the assumed error rates resemble a real attribution feed.

| Disposition | Count | Share |
| --- | --- | --- |
| AUTO_CLEAR | 17,173 | 85.9% |
| ANALYST_REVIEW | 2,012 | 10.1% |
| ESCALATE | 815 | 4.1% |

Analyst-review priority — HIGH 813 · MEDIUM 1,047 · LOW 152.

### 7.2 Misses by injected cause
Each miss is re-scored with one of its injected errors applied at a time to the error-free view. An error that clears the address on its own is a sufficient cause.

| Cause | Meaning | Misses | Share of misses |
| --- | --- | --- | --- |
| `unlabelled_intermediary` | relay wallets the source entity controls are not attributed to it, so the observed distance is too long | 14 | 14.6% |
| `category_mislabel` | the source cluster carries the wrong category label, or none | 47 | 49.0% |
| `commingling_flag_missing` | a real commingling service on the path is not flagged | 0 | 0.0% |
| `commingling_flag_spurious` | an ordinary intermediary is flagged as a commingling service | 15 | 15.6% |
| `value_share_noise` | ordinary estimation noise on the traced value share | 0 | 0.0% |
| `value_share_partial_trace` | only part of the value that moved is traced | 18 | 18.8% |
| `distance_unpublished` | the feed carries no numeric hop distance | 0 | 0.0% |
| `several_errors_each_sufficient` | two or more injected errors, each enough on its own to clear the address | 0 | 0.0% |
| `errors_in_combination` | no single injected error clears the address; together they do | 2 | 2.1% |
| **Total attributed** | | **96** | 100.0% |

### 7.3 Structural gate
Scored on error-free features, the engine auto-cleared **0** of the 1,611 truly tainted addresses. Every miss in 7.1 is therefore attributable to an injected observation error, and 7.2 accounts for each of them. `run_validation.py` exits non-zero if that count is ever above zero.

The gate is deliberately not zero misses on observed features. An engine handed a wrong category label or a spurious commingling flag cannot recover the truth, and the miss count in 7.1 is the measure of that exposure. The gate asserts something narrower and checkable: with correct inputs, no clear cause reaches a truly tainted address at the stated materiality definition.

### 7.4 Head-to-head against a bare exposure cutoff
Naive baseline: send the address to review when exposure is at or above 0.04, clear it otherwise. Same addresses, same features, no named causes.

| Policy | Features | Misses | Recall | Miss rate ≤ (95%) | To a human | Share | Truly tainted per 100 reviewed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Rule set | observed | 96 | 0.9404 | 7.02% | 2,827 | 14.1% | 53.6 |
| Naive cutoff | observed | 83 | 0.9485 | 6.15% | 2,777 | 13.9% | 55.0 |
| Rule set | error-free | 0 | 1.0000 | 0.19% | 2,786 | 13.9% | 57.8 |
| Naive cutoff | error-free | 0 | 1.0000 | 0.19% | 2,807 | 14.0% | 57.4 |

**The rule set does not beat the naive cutoff on this population.** It misses more truly tainted addresses and sends more addresses to a human (96 against 83 misses; 2,827 against 2,777 addresses to a human).

Where the two policies disagree on observed features:

- Cleared by the rule set, kept by the cutoff: 38 addresses, 13 of them truly tainted. In 38 of the 38 the observed distance is beyond the 4-hop limit while observed exposure is still at or above the cutoff.
- Kept by the rule set, cleared by the cutoff: 88 addresses, 0 of them truly tainted. 88 of the 88 have no published hop distance.

Read the error-free rows as what each policy does with correct inputs, and the observed rows as what the assumed attribution errors cost. This comparison counts clear-or-keep decisions only. It does not credit the named reason attached to each clear or the ESCALATE / ANALYST_REVIEW split, which the cutoff does not produce.

### 7.5 What the materiality definition leaves out
Every latent stratum, the positive class first, with what the engine did to each on observed features. The last column is the count auto-cleared on error-free features: clears the engine makes with correct inputs, by design of its clear causes. For the strata below the first row, those clears are latent taint the definition leaves outside the gate.

| Latent stratum | Definition | Addresses | Auto-cleared | Review | Escalate | Auto-cleared on error-free features |
| --- | --- | --- | --- | --- | --- | --- |
| `truly_tainted` | serious source, no commingling service, true share >= 25%, true distance <= 3 | 1,611 | 96 | 771 | 744 | 0 |
| `material_distant` | serious source, no commingling service, true share >= 25%, true distance > 3 | 111 | 50 | 61 | 0 | 35 |
| `moderate_proximate` | serious source, no commingling service, true share 10% to 25%, true distance <= 3 | 358 | 91 | 267 | 0 | 35 |
| `weak_trace` | serious source, no commingling service, all remaining share and distance combinations | 3,719 | 3,524 | 195 | 0 | 3,561 |
| `commingled` | serious source, commingling service on the true path | 1,779 | 1,738 | 31 | 10 | 1,779 |
| `grey_source` | source is a grey category (not in the positive class) | 2,711 | 2,074 | 590 | 47 | 2,093 |
| `benign_source` | source is a benign category | 9,711 | 9,600 | 97 | 14 | 9,711 |

### 7.6 Six seeds — three used for the redesign attempt, three held out
Sections 7.1 to 7.5 report one seed. This is the same comparison on six fixed run seeds, 20,000 stress addresses each. Seeds 42 to 44 are the only seeds the redesign attempt in 7.8 was designed on. Seeds 45 to 47 were held out of that work and scored after the harness was fixed. No engine constant changed as a result of the attempt, so there is no tuned value for the held-out seeds to protect. They are reported so a reader can check that neither this comparison nor the redesign test depends on which seeds were looked at.

Each policy cell is misses / addresses to a human. The two `only` columns count the addresses where the policies disagree, with the truly tainted among them in brackets.

| Run seed | Role | Truly tainted | Rule set | Naive cutoff | Cleared by rule set only | Kept by rule set only | Rule set, hop limit at 6 | Clears on error-free features |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 42 | tuning | 1,611 | 96 / 2,827 | 83 / 2,777 | 38 (13) | 88 (0) | 83 / 2,865 | 0 |
| 43 | tuning | 1,589 | 106 / 2,865 | 90 / 2,813 | 47 (16) | 99 (0) | 90 / 2,912 | 0 |
| 44 | tuning | 1,634 | 105 / 2,951 | 91 / 2,902 | 44 (14) | 93 (0) | 91 / 2,995 | 0 |
| 45 | held out | 1,591 | 118 / 2,807 | 96 / 2,772 | 50 (23) | 85 (1) | 95 / 2,857 | 0 |
| 46 | held out | 1,575 | 107 / 2,854 | 89 / 2,807 | 53 (18) | 100 (0) | 89 / 2,907 | 0 |
| 47 | held out | 1,710 | 114 / 2,955 | 103 / 2,899 | 37 (11) | 93 (0) | 103 / 2,992 | 0 |
| **Seeds 42 to 44** | pooled | 4,834 | 307 / 8,643 | 264 / 8,492 | 129 (43) | 280 (0) | 264 / 8,772 | |
| **Seeds 45 to 47** | pooled | 4,876 | 339 / 8,616 | 288 / 8,478 | 140 (52) | 278 (1) | 287 / 8,756 | |

The rule set had fewer misses than the cutoff on **0 of 3** tuning seeds and **0 of 3** held-out seeds.

- Tuning seeds. **The rule set does not beat the naive cutoff pooled over the 3 tuning seeds.** It misses more truly tainted addresses and sends more addresses to a human (307 against 264 misses; 8,643 against 8,492 addresses to a human).
- Held-out seeds. **The rule set does not beat the naive cutoff pooled over the 3 held-out seeds.** It misses more truly tainted addresses and sends more addresses to a human (339 against 288 misses; 8,616 against 8,478 addresses to a human).

**What the hop limit costs.** The last policy column re-scores the rule set with `max_actionable_hops` moved from its default to the trace horizon (6), so rule 5 can no longer clear on distance alone. It is a sensitivity, not the engine. Pooled over the six seeds it has 551 misses against the cutoff's 552 and the rule set's 646, and sends 17,528 addresses to a human against 16,970 and 17,259. The default hop limit clears 269 addresses the cutoff keeps, 95 of them truly tainted. That is 35.3 truly tainted per 100 cleared; the queue the rule set does send to a human holds 52.5 per 100.

### 7.7 Why the named causes do not separate from the cutoff
Observed features, run seed. Every disposition carries a cause code (`scorer.CAUSES`); rule 5 is split here into its two triggers. `Cutoff decides otherwise` counts the addresses where the naive cutoff makes the opposite clear-or-keep decision.

| Cause | Decision | Fires when | Addresses | Truly tainted | Cutoff decides otherwise | Truly tainted among those |
| --- | --- | --- | --- | --- | --- | --- |
| `benign_category` | clear | label has severity 0 | 9,583 | 47 | 0 | 0 |
| `broken_intermediary` | clear | commingling flag set | 1,874 | 15 | 0 | 0 |
| `de_minimis` | clear | value share under the de-minimis fraction | 4,089 | 0 | 0 | 0 |
| `exposure_under_floor` | clear | exposure under the dilution floor | 1,589 | 21 | 0 | 0 |
| `beyond_hop_limit` | clear | observed distance past the hop limit, exposure at or above the floor | 38 | 13 | 38 | 13 |
| `distance_not_published` | keep | no published distance; held for review | 437 | 157 | 88 | 0 |
| `material_exposure` | keep | exposure at or above the escalation floor | 815 | 744 | 0 | 0 |
| `residual_exposure` | keep | left open for analyst review | 1,575 | 614 | 0 | 0 |

**Redundant with the cutoff.** 4 of the 5 clearing triggers (`benign_category`, `broken_intermediary`, `de_minimis`, `exposure_under_floor`) clear 17,135 addresses and the cutoff clears every one of them too. That is arithmetic, not chance. Exposure is severity x value share x decay^distance, so it can never exceed the value share. A severity of 0 or a commingling flag makes exposure 0, and a value share under 0.02 puts exposure under 0.02, all below the 0.04 cutoff. The dilution floor is the cutoff itself.

**Where the rule set can differ.** Only `beyond_hop_limit` and `distance_not_published`. The hop limit clears addresses the cutoff keeps, and the hold on an unpublished distance keeps addresses the cutoff clears. The table gives how many of each are truly tainted.

**Misses behind a zero exposure.** 62 of the rule set's 96 misses, and the same 62 of the cutoff's 83, arrive with an observed exposure of exactly 0: 47 behind a benign or absent label and 15 behind a commingling flag. Category, exposure and the flag cannot tell them from the other 13,128 zero-exposure addresses, where zero is correct. Only the value share narrows the search: 2,876 zero-exposure addresses carry an observed value share of at least 25%, and 60 of those are truly tainted. That is 2.1 truly tainted per 100 reviewed, against 53.6 per 100 in the rule set's current queue of 2,827. No setting of the engine's constants reaches these addresses, and a rule that sent them all to a human would take the queue from 2,827 to 5,703.

**What is left.** 34 rule-set misses and 21 cutoff misses have a positive observed exposure. Their inputs carry an understated value share, an inflated distance, or a serious source relabelled as a lower-severity one. Each of those errors moves exposure, the one number the cutoff already ranks on. Section 7.8 tests whether using distance and value share separately recovers any of them.

### 7.8 Redesign test — can the same inputs be re-ranked to beat the cutoff?
A redesign of the rules was attempted before the engine's claim was restated. This test is the evidence for the outcome. It asks whether the commingling flag, the observed distance and the value share, used separately instead of through the exposure product, hold information the cutoff wastes.

**Method.** Each address falls in a cell: commingling flag, observed distance, and value-share band (edges 0.02, 0.04, 0.06, 0.08, 0.1, 0.125, 0.15, 0.1875, 0.25, 0.3125, 0.4, 0.6). Cells are ranked by the truly tainted rate seen on the fitting seeds, computed as (truly tainted + 0.5) / (addresses + 10) so a near-empty cell cannot rank first by chance. Cells are kept in rank order while the kept count stays within the cutoff's own review count on the fitting seeds; a cell that does not fit is skipped. The kept cells are then applied to a seed that took no part in the fit. The ranking uses ground-truth labels from the generator, so it is a test of what the inputs contain. It is not a candidate engine and nothing in it is a named cause.

| Arm | Test seed | Role | Fit on seeds | Cutoff: misses / to a human | Re-ranked: misses / to a human | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| Serious labels re-ranked; every other label left to the cutoff | 42 | tuning, left out | 43, 44 | 83 / 2,777 | 81 / 2,825 | `trade` |
| Serious labels re-ranked; every other label left to the cutoff | 43 | tuning, left out | 42, 44 | 90 / 2,813 | 93 / 2,835 | `does_not_beat` |
| Serious labels re-ranked; every other label left to the cutoff | 44 | tuning, left out | 42, 43 | 91 / 2,902 | 99 / 2,844 | `does_not_beat` |
| Serious labels re-ranked; every other label left to the cutoff | 45 | held out | 42, 43, 44 | 96 / 2,772 | 99 / 2,747 | `does_not_beat` |
| Serious labels re-ranked; every other label left to the cutoff | 46 | held out | 42, 43, 44 | 89 / 2,807 | 89 / 2,785 | `matches_misses_fewer_reviews` |
| Serious labels re-ranked; every other label left to the cutoff | 47 | held out | 42, 43, 44 | 103 / 2,899 | 105 / 2,898 | `does_not_beat` |
| Serious labels re-ranked; every other label left to the cutoff | **42 to 44** | pooled | | 264 / 8,492 | 273 / 8,504 | `does_not_beat` |
| Serious labels re-ranked; every other label left to the cutoff | **45 to 47** | pooled | | 288 / 8,478 | 293 / 8,430 | `does_not_beat` |
| Every label re-ranked | 42 | tuning, left out | 43, 44 | 83 / 2,777 | 65 / 2,882 | `trade` |
| Every label re-ranked | 43 | tuning, left out | 42, 44 | 90 / 2,813 | 64 / 2,905 | `trade` |
| Every label re-ranked | 44 | tuning, left out | 42, 43 | 91 / 2,902 | 88 / 2,884 | `beats` |
| Every label re-ranked | 45 | held out | 42, 43, 44 | 96 / 2,772 | 81 / 2,748 | `beats` |
| Every label re-ranked | 46 | held out | 42, 43, 44 | 89 / 2,807 | 71 / 2,776 | `beats` |
| Every label re-ranked | 47 | held out | 42, 43, 44 | 103 / 2,899 | 84 / 2,893 | `beats` |
| Every label re-ranked | **42 to 44** | pooled | | 264 / 8,492 | 217 / 8,671 | `trade` |
| Every label re-ranked | **45 to 47** | pooled | | 288 / 8,478 | 236 / 8,417 | `beats` |

`beats`: fewer misses with no more review volume. `trade`: fewer misses bought with more reviews. `matches_misses_fewer_reviews`: the same misses at lower review volume. `indistinguishable`: the same misses and the same volume. `does_not_beat`: more misses, or the same misses at higher volume. A miss outweighs review cost in this framework, so more misses is a loss whatever the volume does.

**Serious labels only.** The re-ranking beat the cutoff on 0 of 3 left-out tuning seeds and 0 of 3 held-out seeds. Pooled over the held-out seeds it has 293 misses against the cutoff's 288, at 8,430 against 8,478 addresses to a human. Using distance and value share separately found nothing the exposure product misses. The product already trades them off close to the way the truly tainted rate does.

**Every label.** The re-ranking beat the cutoff on 1 of 3 left-out tuning seeds and 3 of 3 held-out seeds. Pooled over the held-out seeds it has 236 misses against 288, at 8,417 against 8,478 addresses to a human. By observed label it sends 805 grey-labelled addresses to a human where the cutoff sends 2,154, 7,547 serious-labelled against 6,324, and 65 benign- or un-labelled against 0. The gain comes from the definition of the positive class, not from the inputs. `Truly tainted` excludes grey sources by definition, so every grey-labelled review the ranking drops costs nothing on this population, and the saving is spent on addresses the cutoff clears. A rule built on that would be fitted to the generator's definition of truth. Whether exposure to a high-risk exchange or a gambling service deserves a human is a policy question this population cannot answer, so no such rule is adopted.

**Outcome.** No rule was changed. Most misses sit behind a zero exposure, where only a broad review of benign-labelled and commingled addresses could reach them (7.7), and the remaining misses sit on the scale the cutoff already ranks. The named causes are kept for what they do provide: a stated reason and a cause code on every disposition, the ESCALATE / ANALYST_REVIEW split, and a hold on unpublished distance. They are not offered as an accuracy gain over the cutoff, and the hop limit costs misses (7.6).

## 8. Volume / funnel impact
Constructed population: 50,000 addresses → 41,259 auto-cleared (82.5%) → 8,741 to a human (17.5%), recall held at 1.0.

Stress population: 20,000 addresses → 17,173 auto-cleared (85.9%) → 2,827 to a human (14.1%), recall 0.9404. The two funnels are not comparable: the populations have different compositions by design.

## 9. Limitations
- **The constructed population is circular.** Its false-positive groups are generated to satisfy the engine's own clear causes (benign category, a path through a commingling service, a value share under 2%, more than 4 hops, exposure under 0.04), and its high-risk groups are generated inside the region no clear cause reaches. Zero misses in 3,055 there shows the rules are implemented as written and catches a regression in them. It does not show the rules hold on cases that were not designed around them. Section 5 shows it cannot distinguish the rule set from a single exposure cutoff.
- **Why the stress population was added, and what it shows.** It takes ground truth from a latent flow model and hands the engine features with attribution error, so the engine meets cases that were not built to match its rules. It shows two things: with correct inputs the engine auto-clears no truly tainted address at the stated materiality definition (the gate in 7.3), and with wrong inputs at the assumed rates it loses the number of addresses in 7.1, to the causes in 7.2.
- **What the stress population does not show.** Its error rates are assumptions, not measurements of any attribution vendor, so stress recall is conditional on them and is not an estimate of live recall. Its latent model gives each address one funding path from one source; an address funded by several illicit sources, each below the materiality line, is not modelled, and the engine's input contract (one strongest exposure) could not represent it. Both populations are synthetic chains, not a real chain graph.
- **The materiality definition is a choice, and the engine clears below it.** Truly tainted means at least 25% of inflow from a serious source within 3 transfers. Latent taint under that line is outside the positive class and outside the gate. On error-free features the engine auto-clears 35 of 358 `moderate_proximate` addresses and 35 of 111 `material_distant` addresses (7.5). Whether those clears are acceptable is a policy decision for the deploying institution; this harness measures them and does not settle it.
- **The structural gate is not a robustness claim.** It establishes that misses come from wrong inputs. It does not make wrong inputs tolerable. The engine has no defence against a wrong category label or a spurious commingling flag, so the attribution feed must be validated in its own right. Calibrate against labelled cases (`tuning.md`).
- **What the rule set is for.** Across the six seeds in 7.6 the rule set had fewer misses than a bare exposure cutoff on 0 of 6 and beat it outright on 0. On the run seed 4 of its 5 clearing triggers never clear an address the cutoff keeps (7.7). Its value is the stated reason and cause code on every disposition, the review / escalate split and the hold on unpublished distance. None of those is scored by the head-to-head, and none is an accuracy claim.
- **The held-out seeds share the generator.** Seeds 45 to 47 were held out of the redesign work, not out of the model of the world. They show the results do not depend on which seeds were examined. They cannot show the results would survive a different latent model, a different materiality definition or different error rates.
- The engine dispositions; the freeze / SAR / off-boarding decision is a documented human action.
- A transparent reference implementation, not a production control.

## 10. Reproduction
```bash
python3 run_validation.py --seed 42 --addresses 50000
```
