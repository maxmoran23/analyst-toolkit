# On-Chain KYT Address-Risk Framework

A runnable, deterministic engine that dispositions blockchain-address KYT flags from
their tainted-path exposure to illicit entities — clearing the remote, immaterial,
benign, and intermediary-broken flags while never auto-clearing material, proximate,
unbroken exposure to a serious illicit source.

**What the named rules are for.** Each disposition carries a stated reason and a
stable cause code, so a reviewer can see why an address was cleared or kept and an
auditor can count decisions by cause. That is the claim. The rules are **not** an
accuracy improvement over a single exposure cutoff: on an independent stress
population the rule set had fewer misses than the cutoff on 0 of 6 seeds, and the
evidence pack shows why.

> **In plain terms:** Crypto-monitoring tools flag any address with a traceable link
> to bad money, which floods analysts with links that don't matter — bad money six
> hops away, a tiny sliver of funds, or funds that passed through a big exchange that
> scrambles the trail. This engine measures how close, how much, and whether an
> exchange broke the trail, then clears the flags it can prove are non-actionable and
> escalates direct, material exposure to sanctioned wallets, mixers, ransomware, and
> darknet markets. It never freezes funds or files a report — a person does that. It
> is tested on two synthetic populations. On 50,000 addresses built around its own
> rules it cut the queue ~83% and missed none of the genuinely risky addresses, which
> shows the rules are implemented as written. On a 20,000-address stress population
> with deliberately faulty input data it missed 96 of 1,611 (6.0%), every one traced
> to a wrong input, and it did no better than a single exposure cutoff on any of six
> seeds. What it adds over that cutoff is a written reason for every decision, not
> better accuracy.

---

<!-- STANDALONE-BRIEF -->
> **This page is written to be read on its own.** You do not need to browse the rest of
> the repository to judge what is here. Links out are optional background, never a
> prerequisite.

|  |  |
|---|---|
| **Who this is for** | Crypto and blockchain-analytics teams screening wallet activity. |
| **The question it answers** | How exposed is this blockchain address to illicit funds, and how close is that exposure? |
| **What it is** | A small, transparent, runnable scoring engine. Every rule, weight, and threshold is written out in [`METHODOLOGY.md`](METHODOLOGY.md) — there is no black box. It is a reference implementation chosen for auditability, **not a production control**. |
| **What it never does** | It never freezes funds, blocks an address, or reports. It distinguishes 'one hop from a mixer' from 'six hops away through an exchange' and hands the analyst the reasoning. |
| **The data** | 100% synthetic. Every person, entity, and account is fictional — the recurring institution is "Harborview Financial Group". No real customer, list entry, or transaction appears anywhere in this repository. |
| **Who decides** | A qualified human, always. Nothing here clears, blocks, freezes, files, designates, or approves on its own. |

### Do not take the numbers on faith — re-derive them

```bash
cd frameworks/onchain-kyt-address-risk
python3 run_validation.py --seed 42 --addresses 50000
```

Pure Python standard library: nothing to install, no network access, about 9 seconds. It prints
the same figures published on this page. A continuous-integration job re-runs it on every
change, on a machine the author does not control — the
[workflow](../../.github/workflows/validate.yml) is public, and every claim across the
pillar is indexed in [`../EVIDENCE.md`](../EVIDENCE.md).

### How to read "recall 1.0000" on this page

The engine missed **none** of the 3,055 truly tainted addresses planted in the test population. Read that the way you would read an attribute sample that came back with zero exceptions: you do not conclude the deviation rate is zero — you conclude it is **below 0.10% at 95% confidence**. That exact one-sided bound is published for every engine in [`../EVIDENCE.md`](../EVIDENCE.md), and it tightens only by testing more true cases. It is a property of this synthetic population, not a forecast about live data.

<!-- /STANDALONE-BRIEF -->

## What it produces

Per flagged address, a disposition (AUTO_CLEAR / ANALYST_REVIEW / ESCALATE) with a
`risk` score, a named reason and a stable `cause` code, from the address's strongest
tainted-path exposure (category severity, hop distance with decay, value share,
intermediary breaks).

## Validation result (seed 42 — see [`evidence/`](evidence/))

The engine is validated on two synthetic populations that do different jobs. Read
them separately; the second is the one that can go wrong.

### Constructed population — implementation test (50,000 addresses)

| Metric | Result |
|---|---|
| Recall on high-risk addresses (FN-safety) | **1.0000 — 0 false negatives** |
| False-positive reduction | **87.9%** |
| Human review-volume cut | **82.5%** (50,000 → 8,741 to a human) |
| Analyst queue precision lift | **6.1% → 35.0%** (~5.7×) |
| Stability | recall 1.0 across 6 seeds; FP-reduction 87.6–88.0% |
| Scale | 200,000 constructed addresses plus the six-seed stress comparison in ~10s |

Per-category clear rate: benign_category 100% · broken_intermediary 100% ·
de_minimis 100% · diluted_distant 100% · ambiguous_residual 0% (the mid-severity band
left open for review).

**Scope of these figures.** This population is circular: its false-positive groups are
generated to satisfy the engine's own clear causes, and its high-risk groups are
generated where no clear cause reaches. Zero misses here shows the rules are
implemented as written and catches a regression. It does not show the rules hold on
cases that were not designed around them, and a bare cutoff that clears exposure
under 0.04 makes the same clear-or-keep decision on all 50,000 addresses.

### Stress population — latent truth, error-prone attribution (20,000 addresses)

Built by [`stress_population.py`](stress_population.py), which does not import the
engine. A latent flow model decides what actually happened to each address; an
attribution layer then hands the engine features with injected error (unlabelled
relay wallets, category mislabels, missing and spurious commingling flags,
value-share error, unpublished hop distance). **Truly tainted** means a serious
illicit source supplies at least 25% of the address's inflow, at most 3 transfers
away, with no commingling service on the path.

| Metric | Result |
|---|---|
| Truly tainted addresses | 1,611 of 20,000 |
| Missed on observed features | **96** — recall **0.9404** |
| Miss rate, exact one-sided 95% upper bound | **7.02%** (recall at least 92.98%) |
| Missed on error-free features (the gate) | **0** |
| To a human | 2,827 (14.1%): 2,012 review, 815 escalate |
| Naive cutoff (exposure ≥ 0.04 to review), same addresses | 83 missed, 2,777 to a human |
| Stability | recall 0.9258–0.9404 across 6 seeds; fewer misses than the cutoff on 0 of 6 |

| Cause of the miss | Misses |
|---|---|
| Source category mislabelled | 47 |
| Partial trace (value share understated) | 18 |
| Spurious commingling flag | 15 |
| Unlabelled relay wallets (observed distance too long) | 14 |
| Errors only in combination | 2 |

**The rule set does not beat the naive cutoff on this population.** It misses more
truly tainted addresses (96 against 83) and sends more addresses to a human (2,827
against 2,777). The two disagree on 126 addresses. The rule set clears 38 the cutoff
keeps, all of them past the 4-hop limit on observed distance with exposure still at
or above the cutoff, and 13 of those are truly tainted. It keeps 88 the cutoff
clears, all with no published hop distance, and none of those is truly tainted. What
the rule set adds over a cutoff is a named reason on every clear and the review /
escalate split, neither of which this comparison scores.

The error rates are assumptions chosen to exercise each failure mode, not measured
vendor error rates, so stress recall is conditional on them and is not an estimate of
live recall. Full tables, including what the materiality definition leaves out, are in
section 7 of [`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md).

### What the rule set earns, and what it does not

A redesign was attempted to make the rules beat the cutoff. It could not be done
honestly, so no rule was changed and the claim was narrowed instead. The harness now
emits the evidence for that on six fixed seeds: 42 to 44, the only seeds the redesign
work looked at, and 45 to 47, held out until the harness was fixed.

| Stress head-to-head, pooled (misses / to a human) | Seeds 42 to 44 | Seeds 45 to 47 (held out) |
|---|---|---|
| Truly tainted | 4,834 | 4,876 |
| Rule set | 307 / 8,643 | 339 / 8,616 |
| Naive cutoff (exposure ≥ 0.04) | 264 / 8,492 | 288 / 8,478 |
| Seeds where the rule set had fewer misses | 0 of 3 | 0 of 3 |

Why the rules add nothing on recall or volume (report sections 7.6 to 7.8):

1. **Four of the five clearing triggers restate the cutoff.** Exposure is
   severity × value share × decay^distance, so it can never exceed the value share. A
   benign label (severity 0) and a commingling flag both make exposure 0, and a value
   share under 2% puts exposure under 0.02. All of that is already below the 0.04
   cutoff, and the dilution floor is the cutoff itself. On seed 42 those four
   triggers clear 17,135 addresses and the cutoff clears every one of them too.
2. **The two clauses that can differ do not help.** The 4-hop limit clears addresses
   the cutoff keeps: 269 across the six seeds, 95 of them truly tainted. The hold on
   an unpublished hop distance keeps addresses the cutoff clears: 558 across the six
   seeds, 1 of them truly tainted. Moving the hop limit out to the trace horizon
   brings misses level with the cutoff (551 against 552) at 558 more reviews.
3. **Most misses are invisible on the inputs.** 62 of the 96 seed-42 misses arrive
   with an observed exposure of exactly 0, behind a wrong benign label or a spurious
   commingling flag. The only way to reach them is to review zero-exposure addresses
   with a large value share: 2,876 addresses to find 60, about 2 per 100 against 54
   per 100 in the current queue.
4. **Re-ranking the same inputs does not beat the cutoff.** A ranking of
   serious-labelled addresses by commingling flag, distance and value-share band,
   fitted on other seeds, had 293 misses against the cutoff's 288 on the held-out
   seeds, at 8,430 against 8,478 addresses to a human. It beat the cutoff on 0 of 6
   test seeds.
5. **The one lever that does win is a policy choice, not a finding.** Letting the
   ranking demote grey-category labels (high-risk exchange, gambling, unhosted
   wallet) gives 236 misses against 288 on the held-out seeds, at 8,417 against 8,478
   addresses to a human. It works because the stress population defines only serious sources as
   truly tainted, so every dropped grey review is free there. A rule built on that
   would be fitted to the generator's definition of truth. Whether grey-category
   exposure deserves a human is for the deploying institution to decide.

The held-out seeds share the generator with the tuning seeds. They show the result
does not depend on which seeds were examined. They cannot show it would survive a
different latent model, materiality definition or set of error rates.

## Run it

```bash
python3 generate_synthetic_data.py --seed 42 --addresses 50000
python3 run_validation.py          --seed 42 --addresses 50000
```

`run_validation.py` regenerates both populations in-memory — deriving each address's
exposure features by running the real `../_lib/graph` taint propagation over a
constructed subgraph — scores them, and writes the evidence pack. It **exits non-zero**
and writes nothing if any of three gates is breached:

| Gate | Population | Fails when |
|---|---|---|
| FN-safety | constructed | any high-risk address is auto-cleared (recall floor 1.0) |
| Absent distance | constructed case | an unpublished hop distance auto-clears |
| Stress structural | stress, all six seeds | a truly tainted address is auto-cleared when scored on its error-free features |

The stress population is deliberately not gated at zero misses: misses caused by
wrong inputs are expected and reported. The gate requires that every one of them is
attributable to an injected observation error and none to the rules.

Every run also scores the stress population on the six fixed seeds (42 to 47) and
runs the redesign test, whatever `--seed` is.

Optional: `--trials 5` (both populations on further seeds), `--addresses 200000`,
`--stress-addresses 100000` (default 20,000), `--no-write`.
`python3 stress_population.py` prints the stress population's latent strata and
injected-error counts on their own.

Ad-hoc: `python3 scorer.py` composes the graph layer with the engine on one example.

## Files

| File | What |
|---|---|
| [`METHODOLOGY.md`](METHODOLOGY.md) | The full spec — exposure features, disposition logic, governance. |
| [`scorer.py`](scorer.py) | The deterministic disposition engine (consumes graph-derived features). Every disposition carries a `cause` code from `CAUSES`. |
| [`../_lib/graph.py`](../_lib/graph.py) | Taint propagation with hop-decay + breaker nodes (the chain-analytics layer). |
| [`generate_synthetic_data.py`](generate_synthetic_data.py) | Constructed population: seeded addresses built around the disposition outcomes; features derived via the graph layer. |
| [`stress_population.py`](stress_population.py) | Stress population: latent flow model for ground truth, attribution layer with injected error. Imports nothing from the engine. |
| [`run_validation.py`](run_validation.py) | Validation harness + evidence for both populations; FN-safety, absent-distance and stress structural gates; six-seed head-to-head against a bare cutoff, clause audit and redesign test. |
| [`tuning.md`](tuning.md) · [`DEPLOYMENT.md`](DEPLOYMENT.md) · [`evidence/`](evidence/) | Recalibration · Copilot mapping · committed run output. |

## Standing caveat

A transparent **reference implementation** for auditability, not a production
control. In production the exposure features come from a chain-analytics vendor
(Chainalysis / TRM / Elliptic), whose cluster attribution accuracy must be validated
alongside this engine — a mis-attributed label propagates into the disposition, and
the stress population measures how often at assumed error rates. The category
severities, hop-decay, and thresholds are illustrative and configurable. All data
synthetic; nothing here screens a real address.
