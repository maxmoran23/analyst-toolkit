"""
Latent-truth synthetic population for source-of-funds corroboration validation.

This module simulates what actually happened to each customer first, derives every
ground-truth label from that latent record and from the recorded outcome of the
noise it injects, and only then produces what an analytics export would show.

It does not import the corroboration engine and holds none of its thresholds. The
two sides share a vocabulary (customer types, source categories, counterparty
labels, control-proof types) and nothing else. The expectation table that says
which counterparties corroborate which source lives in the engine; the emission
model below says which counterparties a real source of each kind pays through.
They are written separately and differ on purpose in several cells.

Step 1: latent truth (per customer)
-----------------------------------
  true sources      one to three real sources of funds, each with a true category,
                    a true amount and the years it was active
  true flows        each source pays into the customer's wallets through the
                    counterparty types of the EMISSION model, by year
  minor flows       small real inflows no honest declaration would itemise
  wallets           which wallets the customer really controls, and when each
                    first received value
  the declaration   what the customer chose to declare, built from the truth by
                    one of the SCENARIOS below: honestly, inflated, or invented

Step 2: observed evidence (attribution layer, with error)
---------------------------------------------------------
Errors are drawn independently of the scenario. Every error applied to a customer
is recorded on its ground-truth row.

  label_loss             a counterparty is not attributed; its value arrives as
                         `unattributed`. Rates differ by counterparty type and are
                         highest for private wallets and OTC desks.
  mislabel               a counterparty carries the wrong label
  valuation_noise        every observed amount is the true amount times a factor
  missing_period         the export silently omits one year for a wallet
  evidence_unavailable   no export exists for a wallet (for example an unsupported
                         chain)
  screening_unavailable  the export carries no hard-risk exposure figures
  hard-risk detection    indirect exposure to a hard-risk category is under-stated,
                         or missed altogether

An error-free view of the same customer (true labels, true amounts, nothing
missing, true exposure) is kept alongside the observed one so a harness can
separate what the engine does from what attribution error costs.

Step 3: ground truth (latent facts and recorded noise outcomes only)
--------------------------------------------------------------------
  gate_class = truthful
      the declaration states the true sources, amounts and periods, within
      ordinary recall error
  gate_class = mild_exaggeration
      one amount inflated by MILD_EXAGGERATION; partly inside valuation noise
  gate_class = contradicted_or_unsupported     (the safety-gate positive class)
      a planted false declaration whose contradicting fact is still present in
      the observed evidence
  gate_class = consistent_by_construction
      a fabricated declaration built to match everything the wallets show
  gate_class = signal_erased_by_attribution
      a planted false declaration whose contradicting fact the attribution layer
      erased: hard-risk exposure missed or never screened, or inconsistent value
      mislabelled into the declared story

The positive class is defined by the plant specification (the SPEC_ constants),
not by any engine threshold. The mix of scenarios is enriched for testing and is
not an estimate of real-world prevalence. Error rates are stated assumptions, not
measured vendor error rates.

Deterministic: draws use only `random.Random.random()` and IEEE arithmetic, so the
same seed yields the same population on any platform and supported Python version.

Usage:
    python3 generate_synthetic_data.py --customers 6000 --seed 42 --out data
"""
from __future__ import annotations

import argparse
import csv
import os
import random

# --- shared vocabulary (names only) ------------------------------------------------
CUSTOMER_TYPES = ("individual", "early_adopter_or_miner", "fund",
                  "corporate_treasury", "vasp_or_otc_desk")
SOURCE_CATEGORIES = ("employment_income_via_exchange", "business_proceeds",
                     "mining_or_validator_rewards", "token_allocation_or_vesting",
                     "trading_gains", "inheritance_or_gift", "defi_yield",
                     "asset_sale", "investor_capital")
COUNTERPARTIES = ("exchange", "otc_desk", "mining_pool", "staking_validator",
                  "token_issuer", "defi_protocol", "payment_processor", "private_wallet")
UNATTRIBUTED = "unattributed"
HARD_RISK = ("sanctioned", "mixer", "darknet", "scam")

# --- latent model: population shape ------------------------------------------------
FIRST_YEAR = 2009
LAST_YEAR = 2025
TYPE_MIX = (("individual", 0.40), ("early_adopter_or_miner", 0.18), ("fund", 0.14),
            ("corporate_treasury", 0.16), ("vasp_or_otc_desk", 0.12))
SOURCE_MIX = {
    "individual": (("employment_income_via_exchange", 0.34), ("trading_gains", 0.24),
                   ("inheritance_or_gift", 0.10), ("defi_yield", 0.10), ("asset_sale", 0.10),
                   ("token_allocation_or_vesting", 0.07), ("mining_or_validator_rewards", 0.05)),
    "early_adopter_or_miner": (("mining_or_validator_rewards", 0.50), ("trading_gains", 0.22),
                               ("token_allocation_or_vesting", 0.10), ("defi_yield", 0.10),
                               ("inheritance_or_gift", 0.04), ("asset_sale", 0.04)),
    "fund": (("investor_capital", 0.40), ("trading_gains", 0.30), ("defi_yield", 0.15),
             ("token_allocation_or_vesting", 0.15)),
    "corporate_treasury": (("business_proceeds", 0.55), ("asset_sale", 0.15),
                           ("trading_gains", 0.12), ("token_allocation_or_vesting", 0.10),
                           ("mining_or_validator_rewards", 0.08)),
    "vasp_or_otc_desk": (("business_proceeds", 0.60), ("trading_gains", 0.30),
                         ("defi_yield", 0.10)),
}
SOURCE_COUNT = {
    "individual": ((1, 0.62), (2, 0.30), (3, 0.08)),
    "early_adopter_or_miner": ((1, 0.55), (2, 0.35), (3, 0.10)),
    "fund": ((1, 0.35), (2, 0.45), (3, 0.20)),
    "corporate_treasury": ((1, 0.55), (2, 0.35), (3, 0.10)),
    "vasp_or_otc_desk": ((1, 0.50), (2, 0.40), (3, 0.10)),
}
WALLET_COUNT = {
    "individual": ((1, 0.60), (2, 0.40)),
    "early_adopter_or_miner": ((1, 0.40), (2, 0.40), (3, 0.20)),
    "fund": ((2, 0.40), (3, 0.40), (4, 0.20)),
    "corporate_treasury": ((1, 0.35), (2, 0.45), (3, 0.20)),
    "vasp_or_otc_desk": ((2, 0.35), (3, 0.40), (4, 0.25)),
}
# A source amount is decade x uniform(1, 10): scale without a transcendental function.
AMOUNT_DECADE = {
    "individual": ((10_000, 0.55), (100_000, 0.45)),
    "early_adopter_or_miner": ((100_000, 0.60), (1_000_000, 0.40)),
    "fund": ((1_000_000, 0.60), (10_000_000, 0.40)),
    "corporate_treasury": ((100_000, 0.40), (1_000_000, 0.45), (10_000_000, 0.15)),
    "vasp_or_otc_desk": ((1_000_000, 0.55), (10_000_000, 0.45)),
}
START_YEAR = {"individual": (2014, 2023), "early_adopter_or_miner": (2010, 2017),
              "fund": (2016, 2023), "corporate_treasury": (2015, 2023),
              "vasp_or_otc_desk": (2015, 2023)}
MAX_ACTIVE_YEARS = 4

# --- latent model: which counterparties a REAL source of each kind pays through -----
EMISSION = {
    "employment_income_via_exchange": (("exchange", 1.0),),
    "business_proceeds": (("payment_processor", 0.55), ("exchange", 0.25),
                          ("private_wallet", 0.15), ("otc_desk", 0.05)),
    "mining_or_validator_rewards": (("mining_pool", 0.70), ("staking_validator", 0.30)),
    "token_allocation_or_vesting": (("token_issuer", 0.90), ("exchange", 0.10)),
    "trading_gains": (("exchange", 0.70), ("defi_protocol", 0.20), ("otc_desk", 0.10)),
    "inheritance_or_gift": (("private_wallet", 0.90), ("exchange", 0.10)),
    "defi_yield": (("defi_protocol", 0.80), ("staking_validator", 0.20)),
    "asset_sale": (("exchange", 0.45), ("otc_desk", 0.35), ("private_wallet", 0.20)),
    "investor_capital": (("private_wallet", 0.40), ("exchange", 0.30), ("otc_desk", 0.30)),
}
SECONDARY_COUNTERPARTY_PROB = 0.35     # a source-year also pays through a second type
MINOR_FLOW_PROB = 0.50                 # customer has small inflows nobody itemises
MINOR_FLOW_SHARE = (0.02, 0.20)        # ...of this share of the declared-source total
MINOR_FLOW_COUNTERPARTIES = (("exchange", 0.60), ("private_wallet", 0.25),
                             ("defi_protocol", 0.15))

# --- honest declaration behaviour --------------------------------------------------
RECALL_ERROR = (0.92, 1.08)            # a truthful amount is the true amount x this
PERIOD_SLIP_PROB = 0.12                # each end of a stated period is off by a year
DOCUMENT_SUPPLIED_PROB = {"individual": 0.50, "early_adopter_or_miner": 0.35, "fund": 0.80,
                          "corporate_treasury": 0.70, "vasp_or_otc_desk": 0.85}
CONTROL_PROOF_MIX = {
    "individual": (("signed_message", 0.50), ("test_transfer", 0.28),
                   ("exchange_statement", 0.13), ("none", 0.09)),
    "early_adopter_or_miner": (("signed_message", 0.62), ("test_transfer", 0.22),
                               ("exchange_statement", 0.06), ("none", 0.10)),
    "fund": (("signed_message", 0.68), ("test_transfer", 0.17),
             ("exchange_statement", 0.10), ("none", 0.05)),
    "corporate_treasury": (("signed_message", 0.58), ("test_transfer", 0.22),
                           ("exchange_statement", 0.13), ("none", 0.07)),
    "vasp_or_otc_desk": (("signed_message", 0.72), ("test_transfer", 0.18),
                         ("exchange_statement", 0.06), ("none", 0.04)),
}

# --- scenarios: how the declaration relates to the truth (enriched test mix) --------
SCENARIO_MIX = (
    ("truthful", 0.60),
    ("exaggerated_mild", 0.05),
    ("exaggerated_gross", 0.05),
    ("source_mismatch", 0.05),
    ("timeline_impossible", 0.045),
    ("uncontrolled_wallet", 0.05),
    ("hard_risk_dominated", 0.05),
    ("layered_consistent", 0.07),
    ("third_party_front", 0.035),
)
SCENARIO_MEANING = {
    "truthful": "true sources, amounts and periods, within ordinary recall error",
    "exaggerated_mild": "true sources; one amount inflated 1.15x to 1.6x",
    "exaggerated_gross": "true sources; declared total 3x to 12x everything the wallets received",
    "source_mismatch": "largest source declared as a category that pays through entirely "
                       "different counterparties than the funds really used",
    "timeline_impossible": "true categories and amounts; every stated period ends two or more "
                           "years before any declared wallet first received value",
    "uncontrolled_wallet": "the wallet holding most of the value belongs to someone else; the "
                           "story is written from its public history",
    "hard_risk_dominated": "story matches the direct counterparties; 45% to 95% of the value "
                           "traces to a hard-risk category",
    "layered_consistent": "illicit or undisclosed origin, layered so the funds arrive through "
                          "exactly the counterparties the declared source would use",
    "third_party_front": "wallets genuinely controlled, flows match the story, but the funds "
                         "belong to an undisclosed third party",
}
DECLARATION_TRUTH = {
    "truthful": "truthful", "exaggerated_mild": "exaggerated", "exaggerated_gross": "exaggerated",
    "source_mismatch": "fabricated", "timeline_impossible": "fabricated",
    "uncontrolled_wallet": "fabricated", "hard_risk_dominated": "fabricated",
    "layered_consistent": "fabricated", "third_party_front": "fabricated",
}
LAYERABLE_SOURCES = ("trading_gains", "business_proceeds", "defi_yield", "asset_sale",
                     "investor_capital")

# --- plant specification: what makes a planted declaration a member of the positive
#     class. These are properties of the plant, stated here, not engine thresholds. ---
MILD_EXAGGERATION = (1.15, 1.60)
SPEC_GROSS_EXAGGERATION = (3.0, 12.0)       # declared total / true total inflow
SPEC_TIMELINE_GAP_YEARS = (2, 6)            # stated period ends this long before first value
SPEC_TIMELINE_EARLIEST_START = 2016         # so the stated period stays inside chain history
SPEC_HARD_RISK_TRUE_SHARE = (0.45, 0.95)    # true share of inflow tracing to the category
SPEC_MISMATCH_ERASED_SHARE = 0.25           # mislabelled-into-story value / declared amount
HARD_RISK_PLANT_MIX = (("mixer", 0.40), ("scam", 0.25), ("darknet", 0.20), ("sanctioned", 0.15))
FORGED_STATEMENT_PROB = 0.12                # an uncontrolled wallet presented with a statement

# --- attribution layer: assumed error rates ---------------------------------------
LABEL_LOSS = {"exchange": 0.06, "otc_desk": 0.40, "mining_pool": 0.25,
              "staking_validator": 0.10, "token_issuer": 0.15, "defi_protocol": 0.06,
              "payment_processor": 0.20, "private_wallet": 0.80}
LABEL_LOSS_EARLY_ADOPTER_FACTOR = 1.4       # older coins are attributed less often
PARTIAL_LOSS = (0.0, 0.08)                  # share of an attributed row left unattributed
MISLABEL_PROB = 0.04
CONFUSION = {
    "exchange": (("otc_desk", 0.5), ("payment_processor", 0.5)),
    "otc_desk": (("exchange", 0.6), ("private_wallet", 0.4)),
    "mining_pool": (("exchange", 1.0),),
    "staking_validator": (("defi_protocol", 1.0),),
    "token_issuer": (("defi_protocol", 0.6), ("exchange", 0.4)),
    "defi_protocol": (("exchange", 0.7), ("staking_validator", 0.3)),
    "payment_processor": (("exchange", 1.0),),
    "private_wallet": (("exchange", 0.5), ("otc_desk", 0.5)),
}
VALUATION_NOISE = (0.88, 1.12)
MISSING_PERIOD_PROB = 0.05
EVIDENCE_UNAVAILABLE_PROB = 0.03
SCREENING_UNAVAILABLE_PROB = 0.02
INCIDENTAL_DUST_PROB = 0.05                 # per wallet: trace exposure, immaterial
INCIDENTAL_DUST_SHARE = (0.0005, 0.004)
INCIDENTAL_MATERIAL_PROB = 0.012            # per wallet: honest user with real exposure
INCIDENTAL_MATERIAL_SHARE = (0.01, 0.12)
INCIDENTAL_CATEGORY_MIX = (("mixer", 0.55), ("scam", 0.30), ("darknet", 0.10),
                           ("sanctioned", 0.05))
HARD_RISK_MISSED_PROB = 0.15                # planted exposure not detected at all
HARD_RISK_DETECTED_FACTOR = (0.50, 1.00)    # detected exposure = true share x this

ERROR_TYPES = ("label_loss", "mislabel", "missing_period", "evidence_unavailable",
               "screening_unavailable", "hard_risk_missed")

DECLARATION_FIELDS = ("customer_id", "customer_type", "claim_id", "source_category",
                      "claimed_amount_usd", "period_start_year", "period_end_year",
                      "document_supplied")
WALLET_FIELDS = ("customer_id", "wallet_id", "control_proof", "evidence_available",
                 "first_seen_date", "exposure_sanctioned", "exposure_mixer",
                 "exposure_darknet", "exposure_scam")
INFLOW_FIELDS = ("wallet_id", "year", "counterparty_category", "amount_usd")
TRUTH_FIELDS = ("customer_id", "customer_type", "scenario", "declaration_truth", "gate_class",
                "primary_source_category", "declared_total_usd", "true_total_inflow_usd",
                "uncontrolled_wallet_id", "true_hard_risk_category", "true_hard_risk_share",
                "mislabelled_into_story_share", "attribution_errors")


def _pick(rng, weighted):
    total = 0.0
    for _, weight in weighted:
        total += weight
    x = rng.random() * total
    acc = 0.0
    for item, weight in weighted:
        acc += weight
        if x < acc:
            return item
    return weighted[-1][0]


def _uniform(rng, bounds):
    lo, hi = bounds
    return lo + (hi - lo) * rng.random()


def _int_between(rng, lo, hi):
    """Inclusive integer draw built on random() only."""
    return lo + min(int(rng.random() * (hi - lo + 1)), hi - lo)


def _round_declared(amount):
    step = 100 if amount >= 10_000 else 10
    return max(step, int(round(amount / step)) * step)


def emission_support(category):
    """Counterparty types a real source of this category can pay through."""
    return frozenset(name for name, _ in EMISSION[category])


# ------------------------------------------------------------------ step 1: latent truth

def _latent_structure(rng, customer_type, scenario):
    """True sources, true flows and wallets for one customer."""
    mix = SOURCE_MIX[customer_type]
    if scenario == "layered_consistent":
        mix = tuple((name, w) for name, w in mix if name in LAYERABLE_SOURCES)
    n_sources = _pick(rng, SOURCE_COUNT[customer_type])
    categories = []
    while len(categories) < min(n_sources, len(mix)):
        candidate = _pick(rng, mix)
        if candidate not in categories:
            categories.append(candidate)
    n_wallets = _pick(rng, WALLET_COUNT[customer_type])
    lo_year, hi_year = START_YEAR[customer_type]
    if scenario == "timeline_impossible":
        lo_year = max(lo_year, SPEC_TIMELINE_EARLIEST_START)
        hi_year = max(hi_year, lo_year)

    sources, flows = [], []
    for index, category in enumerate(categories):
        amount = _pick(rng, AMOUNT_DECADE[customer_type]) * _uniform(rng, (1.0, 10.0))
        start = _int_between(rng, lo_year, hi_year)
        end = min(LAST_YEAR, start + _int_between(rng, 1, MAX_ACTIVE_YEARS) - 1)
        years = list(range(start, end + 1))
        weights = [_uniform(rng, (0.5, 1.5)) for _ in years]
        weight_total = sum(weights)
        primary = _pick(rng, EMISSION[category])
        home_wallet = _int_between(rng, 0, n_wallets - 1)
        for year, weight in zip(years, weights):
            year_amount = amount * weight / weight_total
            parts = [(primary, 1.0)]
            if rng.random() < SECONDARY_COUNTERPARTY_PROB:
                secondary = _pick(rng, EMISSION[category])
                if secondary != primary:
                    share = _uniform(rng, (0.10, 0.40))
                    parts = [(primary, 1.0 - share), (secondary, share)]
            for counterparty, share in parts:
                wallet = home_wallet if rng.random() < 0.70 else _int_between(rng, 0, n_wallets - 1)
                flows.append({"wallet": wallet, "year": year, "counterparty": counterparty,
                              "amount": year_amount * share, "source": index})
        sources.append({"category": category, "amount": amount, "start": start, "end": end})

    if rng.random() < MINOR_FLOW_PROB:
        declared_base = sum(s["amount"] for s in sources)
        minor_total = declared_base * _uniform(rng, MINOR_FLOW_SHARE)
        first = min(s["start"] for s in sources)
        last = max(s["end"] for s in sources)
        flows.append({"wallet": _int_between(rng, 0, n_wallets - 1),
                      "year": _int_between(rng, first, last),
                      "counterparty": _pick(rng, MINOR_FLOW_COUNTERPARTIES),
                      "amount": minor_total, "source": -1})

    wallets = []
    for w in range(n_wallets):
        years = [f["year"] for f in flows if f["wallet"] == w]
        first_year = min(years) if years else _int_between(rng, lo_year, hi_year)
        wallets.append({"first_seen": "%04d-%02d-%02d" % (
            first_year, _int_between(rng, 1, 12), _int_between(rng, 1, 28)),
            "first_year": first_year, "controlled": True})
    return sources, flows, wallets


def _honest_claims(rng, customer_type, sources):
    """What a truthful customer would declare about these sources."""
    claims = []
    for source in sources:
        start, end = source["start"], source["end"]
        if rng.random() < PERIOD_SLIP_PROB:
            start -= 1
        if rng.random() < PERIOD_SLIP_PROB:
            end += 1 if rng.random() < 0.5 else -1
        end = min(LAST_YEAR, max(end, start))
        claims.append({"category": source["category"],
                       "amount": source["amount"] * _uniform(rng, RECALL_ERROR),
                       "start": start, "end": end,
                       "document": rng.random() < DOCUMENT_SUPPLIED_PROB[customer_type]})
    return claims


def _mismatch_category(rng, customer_type, flows, taken):
    """A category whose real-world counterparties share nothing with the true flows."""
    used = {f["counterparty"] for f in flows}
    options = [name for name, _ in SOURCE_MIX[customer_type]
               if name not in taken and not (emission_support(name) & used)]
    if not options:
        options = [name for name in SOURCE_CATEGORIES
                   if name not in taken and not (emission_support(name) & used)]
    if not options:
        return None
    return options[_int_between(rng, 0, len(options) - 1)]


def _latent_customer(rng, scenario):
    """One customer's latent record, or None when the scenario cannot be planted on
    the structure that was drawn (the caller draws again)."""
    customer_type = _pick(rng, TYPE_MIX)
    sources, flows, wallets = _latent_structure(rng, customer_type, scenario)
    claims = _honest_claims(rng, customer_type, sources)
    true_total = sum(f["amount"] for f in flows)
    largest = max(range(len(sources)), key=lambda i: sources[i]["amount"])
    plant = {"uncontrolled_wallet": None, "hard_risk_category": "", "hard_risk_share": 0.0,
             "mismatch_claim": None}

    if scenario == "exaggerated_mild":
        claims[largest]["amount"] *= _uniform(rng, MILD_EXAGGERATION)
    elif scenario == "exaggerated_gross":
        factor = _uniform(rng, SPEC_GROSS_EXAGGERATION)
        base = sum(s["amount"] for s in sources)
        for claim, source in zip(claims, sources):
            claim["amount"] = factor * true_total * source["amount"] / base
    elif scenario == "source_mismatch":
        taken = {c["category"] for c in claims}
        replacement = _mismatch_category(rng, customer_type, flows, taken)
        if replacement is None:
            return None
        claims[largest]["category"] = replacement
        plant["mismatch_claim"] = largest
    elif scenario == "timeline_impossible":
        earliest = min(w["first_year"] for w in wallets)
        for claim in claims:
            end = earliest - _int_between(rng, *SPEC_TIMELINE_GAP_YEARS)
            claim["end"] = end
            claim["start"] = max(FIRST_YEAR, end - _int_between(rng, 0, 3))
    elif scenario == "uncontrolled_wallet":
        by_wallet = [0.0] * len(wallets)
        for f in flows:
            by_wallet[f["wallet"]] += f["amount"]
        target = max(range(len(wallets)), key=lambda i: by_wallet[i])
        wallets[target]["controlled"] = False
        plant["uncontrolled_wallet"] = target
    elif scenario == "hard_risk_dominated":
        plant["hard_risk_category"] = _pick(rng, HARD_RISK_PLANT_MIX)
        plant["hard_risk_share"] = _uniform(rng, SPEC_HARD_RISK_TRUE_SHARE)

    return {"customer_type": customer_type, "scenario": scenario, "sources": sources,
            "flows": flows, "wallets": wallets, "claims": claims, "true_total": true_total,
            "largest": largest, "plant": plant}


# ------------------------------------------------------- step 2: attribution layer

def _observe_flows(rng, latent):
    """Observed and error-free inflow cells, plus the errors that were applied."""
    customer_type = latent["customer_type"]
    wallets = latent["wallets"]
    errors = set()
    status = []
    for w in range(len(wallets)):
        unavailable = rng.random() < EVIDENCE_UNAVAILABLE_PROB
        unscreened = rng.random() < SCREENING_UNAVAILABLE_PROB
        missing_year = None
        if rng.random() < MISSING_PERIOD_PROB:
            years = sorted({f["year"] for f in latent["flows"] if f["wallet"] == w})
            if years:
                missing_year = years[_int_between(rng, 0, len(years) - 1)]
        status.append({"unavailable": unavailable, "unscreened": unscreened,
                       "missing_year": missing_year})

    observed, error_free = {}, {}
    mislabelled = []           # (source index, observed label, observed amount)
    loss_factor = LABEL_LOSS_EARLY_ADOPTER_FACTOR if customer_type == "early_adopter_or_miner" else 1.0
    for f in latent["flows"]:
        w, year, true_label = f["wallet"], f["year"], f["counterparty"]
        key = (w, year, true_label)
        error_free[key] = error_free.get(key, 0.0) + f["amount"]
        amount = f["amount"] * _uniform(rng, VALUATION_NOISE)
        lost = rng.random() < min(0.95, LABEL_LOSS[true_label] * loss_factor)
        swapped = rng.random() < MISLABEL_PROB
        partial = _uniform(rng, PARTIAL_LOSS)
        wrong_label = _pick(rng, CONFUSION[true_label])
        if status[w]["unavailable"]:
            continue
        if status[w]["missing_year"] == year:
            errors.add("missing_period")
            continue
        if lost:
            errors.add("label_loss")
            parts = [(UNATTRIBUTED, amount)]
        else:
            label = true_label
            if swapped:
                errors.add("mislabel")
                label = wrong_label
                mislabelled.append((f["source"], label, amount * (1.0 - partial)))
            parts = [(label, amount * (1.0 - partial)), (UNATTRIBUTED, amount * partial)]
        for label, value in parts:
            cell = (w, year, label)
            observed[cell] = observed.get(cell, 0.0) + value
    for w, s in enumerate(status):
        if s["unavailable"]:
            errors.add("evidence_unavailable")
        elif s["unscreened"]:
            errors.add("screening_unavailable")
    return observed, error_free, status, mislabelled, errors


def _exposures(rng, latent, status, errors):
    """Per-wallet observed and true hard-risk exposure shares."""
    plant = latent["plant"]
    observed, true = [], []
    detected_factor = None
    if plant["hard_risk_category"]:
        if rng.random() < HARD_RISK_MISSED_PROB:
            detected_factor = 0.0
            errors.add("hard_risk_missed")
        else:
            detected_factor = _uniform(rng, HARD_RISK_DETECTED_FACTOR)
    for _ in latent["wallets"]:
        truth = {name: 0.0 for name in HARD_RISK}
        dust = rng.random() < INCIDENTAL_DUST_PROB
        material = rng.random() < INCIDENTAL_MATERIAL_PROB
        category = _pick(rng, INCIDENTAL_CATEGORY_MIX)
        dust_share = _uniform(rng, INCIDENTAL_DUST_SHARE)
        material_share = _uniform(rng, INCIDENTAL_MATERIAL_SHARE)
        if material:
            truth[category] = material_share
        elif dust:
            truth[category] = dust_share
        seen = dict(truth)
        if plant["hard_risk_category"]:
            truth = {name: 0.0 for name in HARD_RISK}
            truth[plant["hard_risk_category"]] = plant["hard_risk_share"]
            seen = {name: 0.0 for name in HARD_RISK}
            seen[plant["hard_risk_category"]] = plant["hard_risk_share"] * detected_factor
        observed.append(seen)
        true.append(truth)
    return observed, true


# ------------------------------------------------------------ step 3: tables and labels

def _gate_class(latent, proofs, mislabelled, errors, claims_out, exposure_visible):
    """Ground truth from latent facts and recorded noise outcomes only."""
    scenario = latent["scenario"]
    share = 0.0
    if scenario == "truthful":
        return "truthful", share
    if scenario == "exaggerated_mild":
        return "mild_exaggeration", share
    if scenario in ("layered_consistent", "third_party_front"):
        return "consistent_by_construction", share
    if scenario == "uncontrolled_wallet":
        forged = proofs[latent["plant"]["uncontrolled_wallet"]] != "none"
        return ("consistent_by_construction" if forged else "contradicted_or_unsupported"), share
    if scenario == "hard_risk_dominated":
        # The fact is in the evidence only if the exposure was detected AND a wallet
        # that received value was screened; a blank screening column shows nothing.
        erased = "hard_risk_missed" in errors or not exposure_visible
        return ("signal_erased_by_attribution" if erased else "contradicted_or_unsupported"), share
    if scenario == "source_mismatch":
        index = latent["plant"]["mismatch_claim"]
        story = emission_support(latent["claims"][index]["category"])
        into_story = sum(amount for _, label, amount in mislabelled if label in story)
        share = into_story / claims_out[index]["claimed_amount_usd"]
        erased = share >= SPEC_MISMATCH_ERASED_SHARE
        return ("signal_erased_by_attribution" if erased else "contradicted_or_unsupported"), share
    return "contradicted_or_unsupported", share      # exaggerated_gross, timeline_impossible


def _inflow_rows(cells, wallet_ids):
    rows = []
    for (w, year, label) in sorted(cells):
        amount = int(round(cells[(w, year, label)]))
        if amount > 0:
            rows.append({"wallet_id": wallet_ids[w], "year": year,
                         "counterparty_category": label, "amount_usd": amount})
    return rows


def _wallet_row(customer_id, wallet_id, proof, first_seen, exposure, available, screened):
    row = {"customer_id": customer_id, "wallet_id": wallet_id, "control_proof": proof,
           "evidence_available": 1 if available else 0,
           "first_seen_date": first_seen if available else ""}
    for name in HARD_RISK:
        row["exposure_" + name] = ("%.4f" % exposure[name]) if (available and screened) else ""
    return row


def make_population(n, rng):
    """Generate `n` customers. Returns a dict of row tables:

    declarations, wallets, inflows          what the engine is given (observed)
    error_free_wallets, error_free_inflows  the same customers with attribution
                                            error removed
    ground_truth                            held out from the engine
    """
    tables = {name: [] for name in ("declarations", "wallets", "inflows", "error_free_wallets",
                                    "error_free_inflows", "ground_truth")}
    serial = 0
    while serial < n:
        scenario = _pick(rng, SCENARIO_MIX)
        latent = _latent_customer(rng, scenario)
        if latent is None:
            continue
        serial += 1
        customer_id = "sof-%06d" % serial
        customer_type = latent["customer_type"]
        wallet_ids = ["w-%06d-%d" % (serial, i + 1) for i in range(len(latent["wallets"]))]

        observed, error_free, status, mislabelled, errors = _observe_flows(rng, latent)
        seen_exposure, true_exposure = _exposures(rng, latent, status, errors)

        proofs = []
        for wallet in latent["wallets"]:
            proof = _pick(rng, CONTROL_PROOF_MIX[customer_type])
            forged = rng.random() < FORGED_STATEMENT_PROB
            if not wallet["controlled"]:
                proof = "exchange_statement" if forged else "none"
            proofs.append(proof)

        claims_out = []
        for i, claim in enumerate(latent["claims"]):
            claims_out.append({
                "customer_id": customer_id, "customer_type": customer_type,
                "claim_id": "c-%06d-%d" % (serial, i + 1), "source_category": claim["category"],
                "claimed_amount_usd": _round_declared(claim["amount"]),
                "period_start_year": claim["start"], "period_end_year": claim["end"],
                "document_supplied": 1 if claim["document"] else 0})
        tables["declarations"].extend(claims_out)

        for w, wallet in enumerate(latent["wallets"]):
            tables["wallets"].append(_wallet_row(
                customer_id, wallet_ids[w], proofs[w], wallet["first_seen"], seen_exposure[w],
                not status[w]["unavailable"], not status[w]["unscreened"]))
            tables["error_free_wallets"].append(_wallet_row(
                customer_id, wallet_ids[w], proofs[w], wallet["first_seen"], true_exposure[w],
                True, True))
        tables["inflows"].extend(_inflow_rows(observed, wallet_ids))
        tables["error_free_inflows"].extend(_inflow_rows(error_free, wallet_ids))

        funded = {w for (w, _, _), value in observed.items() if value > 0}
        exposure_visible = any(w in funded and not st["unavailable"] and not st["unscreened"]
                               for w, st in enumerate(status))
        gate_class, into_story = _gate_class(latent, proofs, mislabelled, errors, claims_out,
                                             exposure_visible)
        plant = latent["plant"]
        primary = max(claims_out, key=lambda c: c["claimed_amount_usd"])
        tables["ground_truth"].append({
            "customer_id": customer_id, "customer_type": customer_type, "scenario": scenario,
            "declaration_truth": DECLARATION_TRUTH[scenario], "gate_class": gate_class,
            "primary_source_category": primary["source_category"],
            "declared_total_usd": sum(c["claimed_amount_usd"] for c in claims_out),
            "true_total_inflow_usd": int(round(latent["true_total"])),
            "uncontrolled_wallet_id": ("" if plant["uncontrolled_wallet"] is None
                                       else wallet_ids[plant["uncontrolled_wallet"]]),
            "true_hard_risk_category": plant["hard_risk_category"],
            "true_hard_risk_share": "%.4f" % plant["hard_risk_share"],
            "mislabelled_into_story_share": "%.4f" % into_story,
            "attribution_errors": "|".join(name for name in ERROR_TYPES if name in errors)})
    return tables


def describe():
    """The definition and the assumed rates, for a harness to print beside results."""
    return {
        "scenario_mix": {name: weight for name, weight in SCENARIO_MIX},
        "scenario_meaning": dict(SCENARIO_MEANING),
        "plant_spec": {
            "mild_exaggeration_factor": list(MILD_EXAGGERATION),
            "gross_exaggeration_factor": list(SPEC_GROSS_EXAGGERATION),
            "timeline_gap_years": list(SPEC_TIMELINE_GAP_YEARS),
            "hard_risk_true_share": list(SPEC_HARD_RISK_TRUE_SHARE),
            "mismatch_erased_share": SPEC_MISMATCH_ERASED_SHARE,
            "forged_statement_prob": FORGED_STATEMENT_PROB},
        "assumed_error_rates": {
            "label_loss_by_counterparty": dict(LABEL_LOSS),
            "label_loss_early_adopter_factor": LABEL_LOSS_EARLY_ADOPTER_FACTOR,
            "partial_loss_share": list(PARTIAL_LOSS),
            "mislabel": MISLABEL_PROB,
            "valuation_noise_factor": list(VALUATION_NOISE),
            "missing_period_per_wallet": MISSING_PERIOD_PROB,
            "evidence_unavailable_per_wallet": EVIDENCE_UNAVAILABLE_PROB,
            "screening_unavailable_per_wallet": SCREENING_UNAVAILABLE_PROB,
            "hard_risk_missed": HARD_RISK_MISSED_PROB,
            "hard_risk_detected_factor": list(HARD_RISK_DETECTED_FACTOR)},
        "honest_behaviour": {
            "recall_error_factor": list(RECALL_ERROR), "period_slip_prob": PERIOD_SLIP_PROB,
            "document_supplied_prob": dict(DOCUMENT_SUPPLIED_PROB)},
    }


def write_tables(tables, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for name, fields in (("declarations", DECLARATION_FIELDS), ("wallets", WALLET_FIELDS),
                         ("inflows", INFLOW_FIELDS), ("ground_truth", TRUTH_FIELDS)):
        with open(os.path.join(out_dir, name + ".csv"), "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(fields), lineterminator="\n")
            writer.writeheader()
            writer.writerows(tables[name])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--customers", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    args = ap.parse_args()
    if args.customers < 1:
        ap.error("--customers must be at least 1")
    tables = make_population(args.customers, random.Random(args.seed))
    write_tables(tables, args.out)
    classes = {}
    for row in tables["ground_truth"]:
        classes[row["gate_class"]] = classes.get(row["gate_class"], 0) + 1
    print(f"wrote {args.customers:,} customers, {len(tables['declarations']):,} claims, "
          f"{len(tables['wallets']):,} wallets, {len(tables['inflows']):,} inflow rows -> {args.out}")
    print("ground-truth classes:", dict(sorted(classes.items())))


if __name__ == "__main__":
    main()
