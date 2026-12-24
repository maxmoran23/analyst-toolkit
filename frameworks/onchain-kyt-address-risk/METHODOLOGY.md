# Methodology — On-Chain KYT Address-Risk Engine

The full specification of the scoring and disposition logic. Every input,
threshold, and rule below exists as a named construct in [`scorer.py`](scorer.py) and
[`../_lib/graph.py`](../_lib/graph.py); those files are the executable form. Evidence:
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md). Shared governance:
[`../GOVERNANCE.md`](../GOVERNANCE.md).

> **In plain terms:** A crypto-monitoring tool flags an address whenever it can trace
> a connection to bad money — a sanctioned wallet, a mixer, a darknet market. But a
> connection isn't the same as risk: the bad money might be six hops away, a tiny
> sliver of the funds, or have passed through a big exchange that scrambles the
> trail. This engine reads how *close*, how *much*, and whether an exchange *broke*
> the trail, then sorts each flag — clear it (with a concrete reason), review it, or
> escalate it (material, direct, unbroken exposure to something serious). It scores
> and routes; it never freezes funds or files a report on its own.

---

## 1. Problem framing and error posture

A KYT / chain-analytics tool flags an address that has any traceable exposure to an
illicit entity. Most flags are not actionable: the exposure is remote, immaterial,
to a benign category, or broken by a commingling intermediary. The error costs are
asymmetric, as in the other frameworks: a **false negative** (clearing material,
proximate exposure to a serious illicit source) is a regulatory failure with zero
tolerance; a **false positive** (keeping a non-actionable flag) is operational cost.

## 2. Exposure features (from the graph layer)

For each address, the chain-analytics layer (`_lib/graph.propagate_taint`) propagates
severity-weighted taint forward from labeled illicit **seed** addresses, decaying
with each hop and each edge's transfer fraction, and stopping at **breaker** nodes
(high-throughput commingling services). It yields the address's strongest exposure:

- `top_category` — the illicit (or benign) category of the strongest exposure.
- `exposure` ∈ [0,1] — `seed_severity × Π(transfer_fraction × hop_decay)` along the
  best path; encodes severity, distance, and value attenuation together.
- `hops` — distance to the seed.
- `amount_fraction` — the traceable value share (∏ of edge value-fractions).
- `via_breaker` — the address is reachable from illicit funds **only** through a
  commingling intermediary, so the taint is not attributable to it.
- `direction` — inbound (received from) or outbound (sent to the illicit entity).

Category severities (illustrative; configure to your analytics taxonomy): sanctioned
/ terrorism-financing 1.0, ransomware / darknet 0.95, mixer 0.92, stolen-funds 0.88,
fraud-proceeds 0.80, scam 0.78, high-risk-exchange 0.60, gambling 0.40, unhosted 0.30;
benign categories (licensed exchange, blue-chip DeFi, merchant, mining pool) 0.0.

## 3. Disposition rules (in firing order)

Named clear causes first; the risk score only ranks what survives. Each rule's name
is returned as `Disposition.cause`, a stable code from `scorer.CAUSES`
(`benign_category`, `broken_intermediary`, `de_minimis`, `distance_not_published`,
`diluted_distant`, `material_exposure` for rule 6, `residual_exposure` for rule 7), so
dispositions can be counted and sampled by cause without parsing the reason text.

1. **AUTO_CLEAR — benign_category.** The category severity is 0 (a licensed exchange,
   blue-chip DeFi, merchant) — the exposure is not illicit at all.
2. **AUTO_CLEAR — broken_intermediary.** `via_breaker` — illicit funds reach the
   address only through a commingling service; attribution is broken downstream.
3. **AUTO_CLEAR — de_minimis.** `amount_fraction < deminimis_fraction` (0.02) — the
   traceable value share is below materiality.
4. **ANALYST_REVIEW — distance_not_published.** `hops is None` at this point in the
   firing order. An address with no traceable path at all is already cleared by rule 1,
   so a null distance here can only mean *the source did not publish one* — which is not
   evidence of remoteness. See §3a.
5. **AUTO_CLEAR — diluted_distant.** `hops > max_actionable_hops` (4) or
   `exposure < dilution_floor` (0.04) — the illicit source is provably too remote.
6. **ESCALATE.** `exposure ≥ escalate_floor` (0.30) — material, proximate, unbroken
   exposure to a serious category; routed for investigation / a SAR or freeze
   decision.
7. **ANALYST_REVIEW** — everything else, priority by risk (HIGH ≥ 0.12, MEDIUM ≥
   0.05, else LOW). Includes the mid-severity ambiguous residual that is neither
   clearable nor escalatable.

## 3a. Hop availability by source — why absent distance is not remoteness

The de-remoteness clear cause requires a distance. Not every source publishes one.

| Source of the exposure features | Hop distance available? |
|---|---|
| This package's `_lib/graph` taint propagation | Yes — an integer, by construction |
| A chain-analytics **exposure/screening export** | Commonly **no** — such material typically carries a binary direct/indirect flag with no numeric depth, and indirect exposure is unbounded in depth by definition |
| A vendor field that explicitly states a minimum hop count | Yes, but it is a *minimum*, and minimums from different vendors are not comparable |

So a caller mapping real vendor material into `AddressAlert` will legitimately produce
`hops = None` on exposures that are real, material, and unbroken. Treating that as
"too remote" would auto-clear genuine exposure — through a package that advertises a
false-negative safety gate. Rule 4 therefore routes absent distance to review rather
than to a clear, and **a caller must never substitute a fabricated hop count** (for
example mapping "indirect" to 2) to obtain a disposition.

This branch is unreachable from the constructed population, so no metric on that
population can verify it. `run_validation.py` therefore constructs the case
directly and gates on it (`absent_distance_gate`), asserting both that absent distance
does not clear and that a *provable* remote source still does. That gate fails the
build while every constructed-population metric stays green — which is precisely the
point: that generator cannot express this failure mode, so coverage of the metric was
never coverage of the risk. The stress population (§3b) does reach the branch, because
its attribution layer withholds the hop distance on a share of addresses, but the
direct gate stays: a population metric is not a substitute for it.

### Why false-negative safety is structural

Material, proximate, unbroken exposure to a serious illicit category cannot satisfy
any clear cause: the category is not benign, the trail is not broken, the value is
not de-minimis, and the source is not diluted/distant. So a genuinely high-risk
address is never auto-cleared **when the features describing it are correct**. The
validation harness enforces this as two build gates: recall floor 1.0 on the
constructed population, and zero auto-clears of truly tainted addresses on error-free
features in the stress population (§3b).

The argument says nothing about wrong features. Every clear cause reads an input
the attribution layer supplies, so a wrong input can satisfy one: a serious source
mislabelled as benign fires rule 1, a spurious commingling flag fires rule 2, an
understated value share fires rule 3 or 5, and unlabelled relay wallets push the
observed distance past rule 5's hop limit. The engine cannot detect any of these.
The stress population measures how often they turn into misses at assumed error
rates.

## 3b. Validation design — two populations, two questions

| | Constructed population | Stress population |
|---|---|---|
| Module | [`generate_synthetic_data.py`](generate_synthetic_data.py) | [`stress_population.py`](stress_population.py) |
| How ground truth is set | By the group an address is generated into | By a latent flow model, before any feature exists |
| How features are set | Chosen so each group lands on one disposition | Derived from the latent record through an attribution layer with injected error |
| Knows the engine's thresholds | Yes — groups are built around them | No — imports nothing from `scorer.py` |
| Question it answers | Are the rules implemented as written? | Do the rules hold on cases not designed around them, and what do wrong inputs cost? |
| Gate | Zero misses (recall floor 1.0) | Zero truly tainted addresses auto-cleared on error-free features |
| Expected misses | None | Some — they are the measurement |

**The constructed population is circular, and is kept for what it is good at.** Its
false-positive groups are generated to satisfy the clear causes in §3 and its
high-risk groups are generated where no clear cause reaches. Zero misses there is an
implementation test and a regression guard. It is not evidence that the rules are
right, and it cannot tell the rule set apart from a single exposure cutoff at the
dilution floor: the two make the same clear-or-keep decision on every address in it.

**The stress population starts from a latent truth.** For each address the generator
first simulates what happened: a source entity with a true category, relay wallets
the entity itself controls, a chain of transfers each carrying a share of the
receiving wallet's inflow, and on some paths a commingling service. Ground truth is
read from that record only. An address is *truly tainted* when a serious illicit
source supplies at least 25% of its inflow, at most 3 transfers away, with no
commingling service on the path (`MATERIAL_SHARE`, `PROXIMATE_HOPS` in
`stress_population.py`).

**The engine then sees an attribution view, not the truth.** Injected independently
of the truth class:

| Injected error | Effect on the features the engine sees |
|---|---|
| `unlabelled_intermediary` | The entity's relay wallets are not attributed to it, so the observed path starts further back and `hops` is too large |
| `category_mislabel` | `top_category` is wrong, or unlabelled |
| `commingling_flag_missing` | A real commingling service is not flagged, so `via_breaker` is false when it should be true |
| `commingling_flag_spurious` | An ordinary intermediary is flagged, so `via_breaker` is true when it should be false |
| `value_share_noise` | Ordinary estimation noise on `amount_fraction` and `exposure` |
| `value_share_partial_trace` | Only part of the value is traced, so `amount_fraction` and `exposure` are understated |
| `distance_unpublished` | `hops` is null and no distance decay can be applied (§3a) |

The harness turns each view into engine features with the same `_lib/graph`
propagation and the same severity table the constructed population uses. The
generator itself holds no engine constant.

**The stress gate is structural, not a miss count.** Each truly tainted address is
scored twice: on its observed features and on its error-free features. A miss on
observed features is expected and reported. A truly tainted address auto-cleared on
*error-free* features fails the build, because no injected error is available to
explain it — the rules themselves cleared it. Each observed miss is then attributed
by applying its injected errors one at a time to the error-free view and recording
which of them is sufficient to clear the address on its own.

**Head-to-head against a naive cutoff.** The same stress addresses are also run
through a one-line policy: exposure at or above 0.04 goes to review, everything else
clears. The report states the comparison in plain words whichever way it falls. On
observed features the two policies can only disagree in two places: the rule set
clears an address past the hop limit that the cutoff keeps, and the rule set keeps an
address with no published distance that the cutoff clears. §3c explains why.

**Six seeds, three held out.** The head-to-head is repeated on six fixed run seeds
whatever `--seed` is: `TUNING_SEEDS` (42 to 44), the only seeds the redesign attempt
in §3c was designed on, and `HELD_OUT_SEEDS` (45 to 47), first scored after the harness
was fixed. The stress structural gate applies to all six. The held-out seeds share
the generator, so they guard against a result that depends on the seeds examined and
nothing more.

**What the materiality definition leaves out.** The definition is a stated choice,
and the engine clears below it by design. On error-free features rule 5 clears any
address whose `severity × value share × hop_decay^hops` falls under the dilution
floor; at the defaults a 14% share three transfers from a lowest-severity serious
source scores 0.78 × 0.14 × 0.7³ ≈ 0.037 and is cleared. Addresses like that are
latent taint outside the positive class and outside the gate. The report's stratum
table counts them, including how many the engine clears on error-free features.
Whether that band is acceptable is a policy decision for the deploying institution.

**Limits of the stress design.** The error rates are assumptions, not measured
vendor rates, so stress recall is conditional on them. Each address has one funding
path from one source; an address funded by several illicit sources, each under the
materiality line, is not modelled, and the engine's input contract (one strongest
exposure) could not represent it. The gate shows that misses come from wrong inputs.
It does not make wrong inputs tolerable.

## 3c. What the rule set claims, and what it does not

**The claim.** The rules attach a stated reason and a cause code to every
disposition, split what stays open into ESCALATE and ANALYST_REVIEW, and hold an
address with no published distance for review. **The rules are not claimed to
improve recall or review volume over a single exposure cutoff at the dilution
floor.** On the stress population the rule set had fewer misses than that cutoff on
none of the six seeds (report section 7.6).

**Why the named causes cannot separate from the cutoff.** This is arithmetic.
`exposure = severity × Π(value share × hop_decay)`, so exposure never exceeds the
value share and is 0 whenever severity is 0.

| Rule | Why the cutoff already makes the same decision |
|---|---|
| 1 benign_category | Severity 0 gives exposure 0, below any positive cutoff |
| 2 broken_intermediary | The graph layer returns exposure 0 behind a breaker |
| 3 de_minimis | Value share under 0.02 gives exposure under 0.02, below the 0.04 cutoff |
| 5 diluted_distant, exposure trigger | The dilution floor is the cutoff |
| 5 diluted_distant, hop trigger | **Can differ.** Clears an address past the hop limit whose exposure is still at or above the floor |
| 4 distance_not_published | **Can differ.** Keeps an address the cutoff would clear |

So the rule set equals the cutoff plus the clears the hop limit adds and the holds
rule 4 adds. The clause audit in report section 7.7 counts each. On the stress
population the hop-limit clears include truly tainted addresses whose distance was
inflated by unlabelled relay wallets, and the rule-4 holds the cutoff would have
cleared are almost never truly tainted, so the rule set ends up with more misses and
more reviews than the cutoff.

**Why no rule on these inputs closes the gap.** The misses fall in two groups.

- *Behind a zero exposure.* A serious source mislabelled as benign or unlabelled, or
  an ordinary intermediary flagged as a commingling service, arrives with exposure
  0. Category, exposure and flag cannot tell it from the far larger number of
  addresses where zero is correct. Only the value share narrows the search, and the
  yield of reviewing zero-exposure addresses with a material value share is a small
  fraction of the yield of the existing queue (section 7.7 gives both figures).
- *On the exposure scale.* An understated value share, an inflated distance or a
  serious source relabelled as a lower-severity category all lower exposure. The
  cutoff ranks on exposure already.

**The redesign test.** Whether distance and value share, used separately, could
recover the second group is an empirical question, and `run_validation.py` tests it
(`redesign_test`, report section 7.8). Addresses are placed in cells by commingling
flag, observed distance and value-share band. Cells are ranked by truly tainted rate
on the fitting seeds and kept in rank order within the cutoff's own review count.
The kept cells are then scored on a seed that took no part in the fit: each tuning
seed in turn with the other two as the fit, then each held-out seed with all three
tuning seeds as the fit. The ranking uses ground-truth labels, so it measures what
the inputs contain. It is not an engine.

Two arms are reported. Re-ranking serious-labelled addresses only, with every other
label left to the cutoff, did not beat the cutoff. Re-ranking every label did, by
sending fewer grey-labelled addresses to a human. That gain comes from the stress
population's definition of the positive class, which excludes grey sources, so every
grey review dropped is free there. Adopting it would fit the engine to the
generator's definition of truth. Whether exposure to a high-risk exchange, a gambling
service or an unhosted wallet deserves a human is a policy decision, and this
population cannot make it. No rule was changed.

**The hop limit.** Rule 5's hop trigger is the one clause measured to cost misses.
The harness reports the rule set re-scored with `max_actionable_hops` at the trace
horizon as a sensitivity (section 7.6): misses come level with the cutoff and review
volume rises. The default is left at 4. Where to draw a distance limit is a policy
statement for the deploying institution, and the sensitivity row states what this
one costs when unlabelled relay wallets inflate the observed distance.
[`tuning.md`](tuning.md) says how to read it.

## 4. Tunable constants

`scorer.Config`: `deminimis_fraction` (0.02), `max_actionable_hops` (4),
`dilution_floor` (0.04), `escalate_floor` (0.30), review bands. The category
severities and the propagation `hop_decay` are the deeper calibration surface. See
[`tuning.md`](tuning.md).

The stress population has its own constants, all in `stress_population.py` and none
shared with the engine: the materiality definition, the latent path distributions,
and the assumed error rates. `run_validation.py` holds the naive baseline cutoff
(`NAIVE_EXPOSURE_CUTOFF`), the default stress size (`STRESS_ADDRESSES_DEFAULT`), the
seed split (`TUNING_SEEDS`, `HELD_OUT_SEEDS`) and the redesign test's band edges and
shrinkage prior (`RERANK_*`). The redesign-test constants were fixed on the tuning
seeds before the held-out seeds were scored.

## 5. Governance and boundaries

Mapped to public guidance per [`../GOVERNANCE.md`](../GOVERNANCE.md) — SR 11-7, FFIEC,
**FATF Recommendation 15 / 16** (virtual assets and the Travel Rule), and Wolfsberg.
The engine dispositions; the freeze / SAR / off-boarding decision is a documented
human action. Note the dependency: the exposure features come from an upstream
chain-analytics vendor whose attribution accuracy must be validated alongside this
engine — a mis-attributed cluster label propagates into this engine's output.
