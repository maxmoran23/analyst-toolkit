# Validation Report — On-Chain KYT Address-Risk Framework

> ILLUSTRATIVE / SYNTHETIC. Figures are produced by running the reference scorer over two seeded, fully synthetic populations whose exposure features are derived by the real `_lib/graph` taint propagation. No real address is represented. Numbers are emitted by `run_validation.py`, not authored.

**Run:** seed `42` · 50,000 addresses · git `cb99279` · 2026-12-24 06:29 UTC

**Headline:** recall on high-risk addresses **1.0000** (false negatives: **0**), false-positive reduction **87.9%**, human review volume cut by **82.5%** (50,000 addresses → 8,741 to a human).

**Read the headline with its scope.** It describes the constructed population, whose groups were built to match the engine's own clear causes. It shows the rules are implemented as written. It does not show they hold on cases that were not designed around them (section 9).

**Stress population (section 7):** 20,000 addresses with ground truth from a latent flow model and features from an error-prone attribution layer. The engine missed **96** of **1,611** truly tainted addresses — recall **0.9404**, exact one-sided 95% upper bound on the miss rate **7.02%** — and sent 2,827 to a human. Every miss traces to an injected observation error. **The rule set does not beat the naive cutoff on this population.** It misses more truly tainted addresses and sends more addresses to a human (96 against 83 misses; 2,827 against 2,777 addresses to a human).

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

## 8. Volume / funnel impact
Constructed population: 50,000 addresses → 41,259 auto-cleared (82.5%) → 8,741 to a human (17.5%), recall held at 1.0.

Stress population: 20,000 addresses → 17,173 auto-cleared (85.9%) → 2,827 to a human (14.1%), recall 0.9404. The two funnels are not comparable: the populations have different compositions by design.

## 9. Limitations
- **The constructed population is circular.** Its false-positive groups are generated to satisfy the engine's own clear causes (benign category, a path through a commingling service, a value share under 2%, more than 4 hops, exposure under 0.04), and its high-risk groups are generated inside the region no clear cause reaches. Zero misses in 3,055 there shows the rules are implemented as written and catches a regression in them. It does not show the rules hold on cases that were not designed around them. Section 5 shows it cannot distinguish the rule set from a single exposure cutoff.
- **Why the stress population was added, and what it shows.** It takes ground truth from a latent flow model and hands the engine features with attribution error, so the engine meets cases that were not built to match its rules. It shows two things: with correct inputs the engine auto-clears no truly tainted address at the stated materiality definition (the gate in 7.3), and with wrong inputs at the assumed rates it loses the number of addresses in 7.1, to the causes in 7.2.
- **What the stress population does not show.** Its error rates are assumptions, not measurements of any attribution vendor, so stress recall is conditional on them and is not an estimate of live recall. Its latent model gives each address one funding path from one source; an address funded by several illicit sources, each below the materiality line, is not modelled, and the engine's input contract (one strongest exposure) could not represent it. Both populations are synthetic chains, not a real chain graph.
- **The materiality definition is a choice, and the engine clears below it.** Truly tainted means at least 25% of inflow from a serious source within 3 transfers. Latent taint under that line is outside the positive class and outside the gate. On error-free features the engine auto-clears 35 of 358 `moderate_proximate` addresses and 35 of 111 `material_distant` addresses (7.5). Whether those clears are acceptable is a policy decision for the deploying institution; this harness measures them and does not settle it.
- **The structural gate is not a robustness claim.** It establishes that misses come from wrong inputs. It does not make wrong inputs tolerable. The engine has no defence against a wrong category label or a spurious commingling flag, so the attribution feed must be validated in its own right. Calibrate against labelled cases (`tuning.md`).
- The engine dispositions; the freeze / SAR / off-boarding decision is a documented human action.
- A transparent reference implementation, not a production control.

## 10. Reproduction
```bash
python3 run_validation.py --seed 42 --addresses 50000
```
