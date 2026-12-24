"""
Validation harness for the source-of-funds corroboration framework.

Generates a latent-truth population (`generate_synthetic_data.py`, which does not
import the engine), scores what the attribution layer reports about it, and writes
the evidence pack. Numbers are emitted here, not hand-written.

BUILD GATES (any breach exits non-zero and writes no evidence):

  safety gate       no planted declaration that the observed evidence contradicts
                    or fails to support may receive STANDARD_REVIEW, on the
                    registered seed and on every trial seed
  error-free gate   scored on evidence with attribution error removed, no planted
                    false declaration whose contradiction is an on-chain fact may
                    receive STANDARD_REVIEW
  boundary gate     missing or unknown evidence never routes to STANDARD_REVIEW,
                    and malformed input raises ValueError (direct construction)
  integrity gate    the engine and the generator share taxonomies, and the engine
                    credits no counterparty the generator's sources never use

MEASURED, NOT GATED: fabricated declarations that match everything the wallets
show. On-chain corroboration cannot detect them; the harness reports how many
reach STANDARD_REVIEW so that nobody mistakes the gate for coverage of them.

Usage:
    python3 run_validation.py
    python3 run_validation.py --seed 42 --customers 6000 --trials 4
    python3 run_validation.py --no-write
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from _lib import attest, metrics, seeding  # noqa: E402
import scorer as S  # noqa: E402
import generate_synthetic_data as G  # noqa: E402

_T0 = time.time()   # wall-clock provenance for the evidence manifest

FRAMEWORK = "source-of-funds-corroboration"
POSITIVE = "contradicted_or_unsupported"
TRUTHFUL = "truthful"
MILD = "mild_exaggeration"
UNDETECTABLE = ("consistent_by_construction", "signal_erased_by_attribution")
STANDARD = S.LOWEST_SCRUTINY_ROUTE
NAIVE_COVERAGE_CUTOFF = 0.80
SWEEPS = (
    ("corroboration_floor", (0.50, 0.65, 0.80, 0.90, 0.95)),
    ("period_grace_years", (0, 1, 2, 3, 5)),
    ("amount_contradiction_multiple", (1.25, 1.5, 2.0, 4.0, 12.0)),
    ("hard_risk_floor", (0.005, 0.05, 0.20, 0.30, 0.50)),
)
SWEEP_NOTE = {
    "corroboration_floor": "share of a claim that consistent attributed inflow must cover",
    "period_grace_years": "years of slack around a stated period, for matching and for the timeline rule",
    "amount_contradiction_multiple": "claimed amount / total observed inflow above which a claim is contradicted",
    "hard_risk_floor": "de minimis share and every severe threshold raised to at least this value",
}
PLANT_SIGNAL = {
    "exaggerated_gross": "declared amount against total observed inflow",
    "source_mismatch": "counterparty labels against the declared source",
    "timeline_impossible": "stated period against wallet first-seen dates",
    "uncontrolled_wallet": "control proof for the wallet holding the value",
    "hard_risk_dominated": "hard-risk exposure share",
}
UNDETECTABLE_WHY = {
    ("consistent_by_construction", "layered_consistent"):
        "funds layered to arrive through the counterparties the declared source uses",
    ("consistent_by_construction", "third_party_front"):
        "wallets really controlled, flows match; the beneficial owner is someone else",
    ("consistent_by_construction", "uncontrolled_wallet"):
        "wallet not controlled, presented with a forged or borrowed exchange statement",
    ("signal_erased_by_attribution", "hard_risk_dominated"):
        "hard-risk exposure exists but was not detected, or the funded wallets were not screened",
    ("signal_erased_by_attribution", "source_mismatch"):
        "inconsistent counterparties were mislabelled into the declared story",
}
UNDETECTABLE_CONTROL = {
    ("consistent_by_construction", "layered_consistent"):
        "independent documents for the declared source; transaction-pattern monitoring",
    ("consistent_by_construction", "third_party_front"):
        "beneficial-ownership enquiry; third-party confirmation of the source",
    ("consistent_by_construction", "uncontrolled_wallet"):
        "signed message or test transfer; statement confirmed with the issuing exchange",
    ("signal_erased_by_attribution", "hard_risk_dominated"):
        "a second attribution source; re-screening as labels mature",
    ("signal_erased_by_attribution", "source_mismatch"):
        "a second attribution source; documents for the declared source",
}


# ------------------------------------------------------------------------- scoring

def prepare_view(tables, view):
    """Validated engine facts for one view of the population, keyed by customer."""
    prefix = "" if view == "observed" else "error_free_"
    declarations = S.declarations_from_rows(
        tables["declarations"], tables[prefix + "wallets"], tables[prefix + "inflows"])
    return [S.prepare(d) for d in declarations]


def assess_all(facts, config):
    return [S.assess(f, config) for f in facts]


def join(tables, assessments):
    truth = {row["customer_id"]: row for row in tables["ground_truth"]}
    records = []
    for a in assessments:
        row = truth[a.customer_id]
        records.append({"truth": row, "gate_class": row["gate_class"], "scenario": row["scenario"],
                        "assessment": a, "route": a.route})
    return records


def _rate(count, total):
    return round(count / total, 4) if total else 0.0


def _route_counts(records):
    counts = {route: 0 for route in S.ROUTES}
    for r in records:
        counts[r["route"]] += 1
    return counts


def _route_row(records):
    counts = _route_counts(records)
    n = len(records)
    return {"n": n, **counts, "standard_rate": _rate(counts[STANDARD], n),
            "escalate_rate": _rate(counts["ESCALATE"], n)}


def _group(records, key):
    groups = {}
    for r in records:
        groups.setdefault(key(r), []).append(r)
    return {name: groups[name] for name in sorted(groups)}


def operating_point(records):
    positives = [r for r in records if r["gate_class"] == POSITIVE]
    truthful = [r for r in records if r["gate_class"] == TRUTHFUL]
    gated = positives + truthful
    conf = metrics.confusion([1 if r["gate_class"] == POSITIVE else 0 for r in gated],
                             [0 if r["route"] == STANDARD else 1 for r in gated])
    leaked = [r for r in positives if r["route"] == STANDARD]

    by_plant = {}
    for scenario, group in _group(positives, lambda r: r["scenario"]).items():
        row = _route_row(group)
        first = {}
        for r in group:
            code = r["assessment"].route_reasons[0]
            first[code] = first.get(code, 0) + 1
        row["leading_route_reason"] = max(sorted(first), key=lambda c: first[c])
        row["signal"] = PLANT_SIGNAL[scenario]
        by_plant[scenario] = row

    total = len(records)
    funnel = _route_counts(records)
    return {
        "confusion": conf.as_dict(),
        "confusion_scope": "planted contradicted-or-unsupported declarations against truthful "
                           "declarations; predicted positive = any route other than STANDARD_REVIEW",
        "fn_count": conf.fn,
        "fn_leaked_examples": [S.explain(r["assessment"]) for r in leaked[:5]],
        "bound": attest.false_negative_bound(len(positives), conf.fn) if positives else None,
        "positive_class_by_plant": by_plant,
        "funnel": funnel,
        "funnel_by_gate_class": {name: _route_row(group)
                                 for name, group in _group(records, lambda r: r["gate_class"]).items()},
        "volume": {"total_customers": total, "standard_review": funnel[STANDARD],
                   "request_information": funnel["REQUEST_INFORMATION"],
                   "escalate": funnel["ESCALATE"],
                   "standard_review_share": _rate(funnel[STANDARD], total)},
    }


def truthful_burden(records, error_free_records):
    truthful = [r for r in records if r["gate_class"] == TRUTHFUL]
    by_type = {name: _route_row(group)
               for name, group in _group(truthful, lambda r: r["truth"]["customer_type"]).items()}
    by_source = {name: _route_row(group) for name, group in
                 _group(truthful, lambda r: r["truth"]["primary_source_category"]).items()}

    claim_tiers = {}
    for r in truthful:
        for claim in r["assessment"].claims:
            row = claim_tiers.setdefault(claim.category, {"claims": 0, **{t: 0 for t in S.TIERS}})
            row["claims"] += 1
            row[claim.tier] += 1
    for row in claim_tiers.values():
        row["corroborated_rate"] = _rate(row["CORROBORATED"], row["claims"])
    claim_tiers = {name: claim_tiers[name] for name in sorted(claim_tiers)}

    held = [r for r in truthful if r["route"] != STANDARD]
    reasons = {}
    for r in held:
        codes = set(r["assessment"].route_reasons)
        for claim in r["assessment"].claims:
            if claim.tier != "CORROBORATED":
                codes.update(claim.reasons)
        codes.discard("SUPPORT_MEETS_CORROBORATION_FLOOR")   # accompanies a cap; not a hold reason
        for code in codes:
            reasons[code] = reasons.get(code, 0) + 1
    reasons = {code: {"customers": n, "share_of_held": _rate(n, len(held))}
               for code, n in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))}

    free = [r for r in error_free_records if r["gate_class"] == TRUTHFUL]
    return {"overall": _route_row(truthful), "by_customer_type": by_type,
            "by_primary_source_category": by_source, "claim_tiers_by_source_category": claim_tiers,
            "reasons_among_held": reasons, "held": len(held),
            "error_free_overall": _route_row(free)}


def undetectable_summary(records):
    rows = {}
    for (gate_class, scenario), group in _group(
            [r for r in records if r["gate_class"] in UNDETECTABLE],
            lambda r: (r["gate_class"], r["scenario"])).items():
        row = _route_row(group)
        row.update(gate_class=gate_class, scenario=scenario,
                   why=UNDETECTABLE_WHY[(gate_class, scenario)],
                   control=UNDETECTABLE_CONTROL[(gate_class, scenario)])
        rows[f"{gate_class}/{scenario}"] = row
    by_class = {name: _route_row([r for r in records if r["gate_class"] == name])
                for name in UNDETECTABLE}
    combined = _route_row([r for r in records if r["gate_class"] in UNDETECTABLE])
    truthful = _route_row([r for r in records if r["gate_class"] == TRUTHFUL])
    return {"by_mechanism": rows, "by_class": by_class, "combined": combined,
            "truthful_reference": truthful,
            "mild_exaggeration": _route_row([r for r in records if r["gate_class"] == MILD])}


def error_free_summary(records):
    planted = [r for r in records if r["gate_class"] in (POSITIVE, "signal_erased_by_attribution")]
    leaked = [r for r in planted if r["route"] == STANDARD]
    return {"planted_on_chain_contradictions": len(planted),
            "standard_review_on_error_free_evidence": len(leaked),
            "leaked_examples": [S.explain(r["assessment"]) for r in leaked[:5]],
            "by_gate_class": {name: _route_row(group) for name, group in
                              _group(planted, lambda r: r["gate_class"]).items()},
            "passed": not leaked}


# ------------------------------------------------------------------------ baselines

def baselines(records, with_bounds=True):
    """Two single-number policies on the same records: STANDARD_REVIEW when a coverage
    figure is at or above the cutoff, otherwise not."""
    def raw(r):
        a = r["assessment"]
        return a.observed_inflow_usd / a.declared_total_usd >= NAIVE_COVERAGE_CUTOFF

    def matched(r):
        return r["assessment"].coverage_ratio >= NAIVE_COVERAGE_CUTOFF

    def engine(r):
        return r["route"] == STANDARD

    positives = [r for r in records if r["gate_class"] == POSITIVE]
    truthful = [r for r in records if r["gate_class"] == TRUTHFUL]
    undetectable = [r for r in records if r["gate_class"] in UNDETECTABLE]
    out = {}
    for name, clears, meaning in (
            ("engine", engine, "the rule set"),
            ("raw_inflow_coverage", raw,
             "total inflow to declared wallets / declared total, any counterparty, any wallet"),
            ("matched_coverage", matched,
             "the engine's coverage ratio alone, without the control, evidence, timeline, "
             "amount or hard-risk checks")):
        misses = [r for r in positives if clears(r)]
        by_plant = {}
        for r in misses:
            by_plant[r["scenario"]] = by_plant.get(r["scenario"], 0) + 1
        bound = (round(attest.false_negative_bound(len(positives), len(misses))["fn_rate_upper_bound"], 6)
                 if with_bounds else None)
        out[name] = {
            "policy": meaning, "cutoff": None if name == "engine" else NAIVE_COVERAGE_CUTOFF,
            "positives": len(positives), "misses": len(misses),
            "miss_rate": _rate(len(misses), len(positives)),
            "miss_rate_upper_bound_95": bound,
            "misses_by_plant": {k: by_plant[k] for k in sorted(by_plant)},
            "truthful_standard": sum(1 for r in truthful if clears(r)),
            "truthful_standard_rate": _rate(sum(1 for r in truthful if clears(r)), len(truthful)),
            "undetectable_standard_rate": _rate(sum(1 for r in undetectable if clears(r)),
                                                len(undetectable)),
            "standard_total": sum(1 for r in records if clears(r))}
    return out


def baseline_verdict(base):
    """The comparison in plain words, chosen from the computed counts."""
    e = base["engine"]
    sentences, trades = [], 0
    for name, label in (("raw_inflow_coverage", "raw inflow coverage"),
                        ("matched_coverage", "matched coverage alone")):
        b = base[name]
        counts = (f"({e['misses']:,} against {b['misses']:,} misses in {e['positives']:,}; "
                  f"{e['truthful_standard_rate']:.1%} against {b['truthful_standard_rate']:.1%} "
                  f"of truthful declarations at STANDARD_REVIEW)")
        if e["misses"] < b["misses"]:
            if e["truthful_standard_rate"] < b["truthful_standard_rate"]:
                trades += 1
                sentences.append(
                    f"Against {label}, the rule set misses fewer planted declarations and "
                    f"sends fewer truthful declarations to STANDARD_REVIEW {counts}.")
            else:
                sentences.append(
                    f"Against {label}, the rule set misses fewer planted declarations "
                    f"without holding more truthful ones {counts}.")
        elif e["misses"] == b["misses"]:
            sentences.append(f"**The rule set does not beat {label} on misses** {counts}.")
        else:
            sentences.append(f"**The rule set misses more than {label}** {counts}.")
    if trades:
        sentences.append(("Each comparison" if trades > 1 else "That") + " is a trade: fewer "
                         "misses, bought with more information requests on truthful customers.")
    return " ".join(sentences)


# ---------------------------------------------------------------------------- sweep

def sweep_config(config, dial, value):
    if dial == "hard_risk_floor":
        changes = {"hard_risk_de_minimis_share": max(config.hard_risk_de_minimis_share, value)}
        for name in S.HARD_RISK_CATEGORIES:
            field = "hard_risk_severe_" + name
            changes[field] = max(getattr(config, field), value)
        return dataclasses.replace(config, **changes)
    return dataclasses.replace(config, **{dial: value})


def threshold_sweep(tables, facts, config, base_routes):
    truth = {row["customer_id"]: row["gate_class"] for row in tables["ground_truth"]}
    classes = [truth[f.customer_id] for f in facts]
    n = {name: classes.count(name) for name in (POSITIVE, TRUTHFUL, MILD)}
    n_undetectable = sum(1 for c in classes if c in UNDETECTABLE)
    rows = []
    for dial, values in SWEEPS:
        for value in values:
            candidate = sweep_config(config, dial, value)
            S.validate_config(candidate)
            at_operating_point = candidate == config
            routes = base_routes if at_operating_point else [S.assess(f, candidate).route for f in facts]
            tally = {"miss": 0, "pos_escalate": 0, "truthful_std": 0, "truthful_esc": 0,
                     "undetectable_std": 0, "mild_std": 0}
            for route, gate_class in zip(routes, classes):
                if gate_class == POSITIVE:
                    tally["miss"] += route == STANDARD
                    tally["pos_escalate"] += route == "ESCALATE"
                elif gate_class == TRUTHFUL:
                    tally["truthful_std"] += route == STANDARD
                    tally["truthful_esc"] += route == "ESCALATE"
                elif gate_class == MILD:
                    tally["mild_std"] += route == STANDARD
                else:
                    tally["undetectable_std"] += route == STANDARD
            rows.append({
                "dial": dial, "value": value,
                "operating_point": int(at_operating_point),
                "positives": n[POSITIVE], "positives_standard_review": tally["miss"],
                "positives_escalated": tally["pos_escalate"],
                "truthful_standard_rate": _rate(tally["truthful_std"], n[TRUTHFUL]),
                "truthful_escalate_rate": _rate(tally["truthful_esc"], n[TRUTHFUL]),
                "mild_exaggeration_standard_rate": _rate(tally["mild_std"], n[MILD]),
                "undetectable_standard_rate": _rate(tally["undetectable_std"], n_undetectable)})
    return rows


# ---------------------------------------------------------------------------- gates

def integrity_gate():
    """The plant specification guarantees that a source-mismatch plant shares no
    counterparty with its declared story only if the engine credits nothing the
    generator's sources never pay through. Check it rather than assume it."""
    failures = []
    for name, ours, theirs in (
            ("customer types", S.CUSTOMER_TYPES, G.CUSTOMER_TYPES),
            ("source categories", S.SOURCE_CATEGORIES, G.SOURCE_CATEGORIES),
            ("hard-risk categories", S.HARD_RISK_CATEGORIES, G.HARD_RISK),
            ("counterparty labels", S.COUNTERPARTY_CATEGORIES, G.COUNTERPARTIES + (G.UNATTRIBUTED,))):
        if set(ours) != set(theirs):
            failures.append(f"engine and generator disagree on {name}")
    credited_never_emitted, emitted_not_credited = {}, {}
    for category in S.SOURCE_CATEGORIES:
        expected = S.EXPECTED_COUNTERPARTIES[category]
        emitted = G.emission_support(category)
        if expected - emitted:
            credited_never_emitted[category] = sorted(expected - emitted)
        if emitted - expected:
            emitted_not_credited[category] = sorted(emitted - expected)
    for category, labels in credited_never_emitted.items():
        failures.append(f"engine credits {labels} for {category}, which the generator's "
                        f"{category} sources never pay through")
    return failures, {"credited_never_emitted": credited_never_emitted,
                      "emitted_not_credited": emitted_not_credited}


def _clean_probe(**wallet_changes):
    wallet = dict(wallet_id="w-probe-1", control_proof="signed_message", evidence_available=True,
                  first_seen_date="2019-03-01",
                  inflows=(S.InflowFact(2019, "exchange", 60_000), S.InflowFact(2020, "exchange", 45_000)),
                  exposure_sanctioned=0.0, exposure_mixer=0.0, exposure_darknet=0.0, exposure_scam=0.0)
    wallet.update(wallet_changes)
    return wallet


def _probe(claim=None, wallets=None, customer_type="individual"):
    claim_fields = dict(claim_id="c-probe-1", category="employment_income_via_exchange",
                        claimed_amount_usd=100_000, period_start_year=2019, period_end_year=2020,
                        document_supplied=False)
    claim_fields.update(claim or {})
    wallets = [_clean_probe()] if wallets is None else wallets
    return S.Declaration(customer_id="sof-probe", customer_type=customer_type,
                         claims=(S.SourceClaim(**claim_fields),),
                         wallets=tuple(S.WalletEvidence(**w) for w in wallets))


def boundary_gate(config):
    """Missing or unknown evidence must never reach STANDARD_REVIEW, and malformed input
    must raise. The population exercises most of these, but a population-level rate
    cannot prove a branch, so each case is constructed directly and asserted on."""
    failures = []
    if S.score_declaration(_probe(), config).route != STANDARD:
        failures.append("control probe: a fully corroborated, fully evidenced declaration did "
                        "not reach STANDARD_REVIEW, so the probes below prove nothing")

    missing = dict(wallet_id="w-probe-2", control_proof="signed_message", evidence_available=False)
    never_standard = {
        "a second wallet with no evidence export": _probe(wallets=[_clean_probe(), missing]),
        "the only wallet has no evidence export": _probe(wallets=[missing]),
        "no hard-risk screening on the wallet": _probe(wallets=[_clean_probe(
            exposure_sanctioned=None, exposure_mixer=None, exposure_darknet=None, exposure_scam=None)]),
        "one hard-risk category not screened": _probe(wallets=[_clean_probe(exposure_mixer=None)]),
        "no control proof": _probe(wallets=[_clean_probe(control_proof="none")]),
        "a second, empty wallet with no control proof": _probe(wallets=[_clean_probe(), dict(
            wallet_id="w-probe-2", control_proof="none", evidence_available=True,
            first_seen_date="2021-01-01", inflows=(), exposure_sanctioned=0.0, exposure_mixer=0.0,
            exposure_darknet=0.0, exposure_scam=0.0)]),
        "no wallets declared": _probe(wallets=[]),
        "trace sanctioned exposure": _probe(wallets=[_clean_probe(exposure_sanctioned=0.0005)]),
        "stated period ends before the wallet existed": _probe(
            claim=dict(period_start_year=2014, period_end_year=2016)),
        "claim far above everything the wallet received": _probe(claim=dict(claimed_amount_usd=900_000)),
        "all inflow unattributed": _probe(wallets=[_clean_probe(
            inflows=(S.InflowFact(2019, "unattributed", 105_000),))]),
        "document-dependent source, no document": _probe(
            claim=dict(category="asset_sale", document_supplied=False)),
        "document-dependent customer type, no document": _probe(
            customer_type="vasp_or_otc_desk", claim=dict(category="trading_gains")),
    }
    for label, declaration in never_standard.items():
        if S.score_declaration(declaration, config).route == STANDARD:
            failures.append(f"reached STANDARD_REVIEW with {label}")

    nan = float("nan")
    must_raise = {
        "unregistered customer type": lambda: _probe(customer_type="charity"),
        "unregistered source category": lambda: _probe(claim=dict(category="lottery_win")),
        "unregistered counterparty label": lambda: _probe(wallets=[_clean_probe(
            inflows=(S.InflowFact(2019, "casino", 105_000),))]),
        "unregistered control proof": lambda: _probe(wallets=[_clean_probe(control_proof="screenshot")]),
        "NaN claimed amount": lambda: _probe(claim=dict(claimed_amount_usd=nan)),
        "zero claimed amount": lambda: _probe(claim=dict(claimed_amount_usd=0)),
        "boolean claimed amount": lambda: _probe(claim=dict(claimed_amount_usd=True)),
        "negative inflow": lambda: _probe(wallets=[_clean_probe(
            inflows=(S.InflowFact(2019, "exchange", -5.0),))]),
        "NaN inflow": lambda: _probe(wallets=[_clean_probe(inflows=(S.InflowFact(2019, "exchange", nan),))]),
        "exposure above 1": lambda: _probe(wallets=[_clean_probe(exposure_mixer=1.5)]),
        "NaN exposure": lambda: _probe(wallets=[_clean_probe(exposure_scam=nan)]),
        "exposure shares summing above 1": lambda: _probe(wallets=[_clean_probe(
            exposure_mixer=0.7, exposure_scam=0.6)]),
        "period start after period end": lambda: _probe(
            claim=dict(period_start_year=2021, period_end_year=2019)),
        "year outside the supported range": lambda: _probe(claim=dict(period_start_year=1999)),
        "non-integer year": lambda: _probe(claim=dict(period_end_year=2020.0)),
        "document flag that is not a boolean": lambda: _probe(claim=dict(document_supplied=1)),
        "inflow before the wallet's first-seen date": lambda: _probe(wallets=[_clean_probe(
            first_seen_date="2020-06-01")]),
        "malformed first-seen date": lambda: _probe(wallets=[_clean_probe(first_seen_date="03/2019")]),
        "compact first-seen date": lambda: _probe(wallets=[_clean_probe(first_seen_date="20190301")]),
        "evidence marked unavailable but facts supplied": lambda: _probe(wallets=[_clean_probe(
            evidence_available=False)]),
        "evidence available but no first-seen date": lambda: _probe(wallets=[_clean_probe(
            first_seen_date=None)]),
        "duplicate wallet identifiers": lambda: _probe(wallets=[_clean_probe(), _clean_probe()]),
        "declaration with no claims": lambda: S.Declaration("sof-probe", "individual", (), ()),
    }
    for label, build in must_raise.items():
        try:
            S.score_declaration(build(), config)
        except ValueError:
            continue
        failures.append(f"accepted {label} without raising ValueError")
    for label, changes in (("partial floor above corroboration floor", dict(partial_floor=0.9)),
                           ("negative period grace", dict(period_grace_years=-1)),
                           ("NaN corroboration floor", dict(corroboration_floor=nan)),
                           ("amount multiple below 1", dict(amount_contradiction_multiple=0.5))):
        try:
            S.score_declaration(_probe(), dataclasses.replace(config, **changes))
        except ValueError:
            continue
        failures.append(f"accepted a configuration with {label}")
    return failures, {"never_standard_probes": len(never_standard),
                      "must_raise_probes": len(must_raise) + 4}


# --------------------------------------------------------------------------- report

def _pct(value):
    return f"{value:.1%}"


def _route_cells(row):
    return f"{row['n']:,} | {row[STANDARD]:,} | {row['REQUEST_INFORMATION']:,} | {row['ESCALATE']:,}"


def render_report(m, config):
    op = m["operating_point"]
    c = op["confusion"]
    v = op["volume"]
    burden = m["truthful_burden"]
    und = m["undetectable"]
    free = m["error_free_view"]
    base = m["baselines"]
    man = m["manifest"]
    definition = m["population_definition"]
    spec = definition["plant_spec"]
    rates = definition["assumed_error_rates"]
    summary = m["trial_summary"]
    n_pos = c["tp"] + c["fn"]
    L = []
    A = L.append

    A("# Validation Report — Source-of-Funds Corroboration Framework")
    A("")
    A("> ILLUSTRATIVE / SYNTHETIC. Figures are produced by running the reference engine over a "
      "seeded, fully synthetic population generated from a latent truth. No real customer, "
      "wallet, address or list entry is represented. Numbers are emitted by "
      "`run_validation.py`, not authored.")
    A("")
    A(f"**Run:** seed `{man['seed']}` · {man['customers']:,} customers · git `{man['git_sha']}` · "
      f"{man['generated_utc']}")
    A("")
    A(f"**Headline:** of **{n_pos:,}** planted declarations that the observed evidence "
      f"contradicts or fails to support, **{op['fn_count']}** received STANDARD_REVIEW "
      f"(exact one-sided 95% upper bound on the miss rate "
      f"**{op['bound']['fn_rate_upper_bound']:.2%}**). "
      f"**{_pct(burden['overall']['standard_rate'])}** of truthful declarations reached "
      f"STANDARD_REVIEW; the rest were asked for information or escalated.")
    A("")
    A(f"**Read the headline with its limit.** Fabricated declarations that match everything "
      f"the wallets show are outside that gate, because on-chain corroboration cannot detect "
      f"them. **{und['combined'][STANDARD]:,} of {und['combined']['n']:,}** "
      f"({_pct(und['combined']['standard_rate'])}) such declarations in this population "
      f"received STANDARD_REVIEW, against {_pct(und['truthful_reference']['standard_rate'])} of "
      f"truthful ones (section 7).")
    A("")

    A("## 1. Methodology summary")
    A("A customer declares one or more sources of funds, each with a category, an amount and "
      "a period, and lists wallets with a control-proof type. The engine pools attributed "
      "inflow from wallets that carry a control proof, matches it to each claim by expected "
      "counterparty and period, and assigns a tier: CORROBORATED, PARTIALLY_CORROBORATED, "
      "UNCORROBORATED or CONTRADICTED. A claim is CONTRADICTED when its stated period ends "
      "before any declared wallet received value, when its amount exceeds everything the "
      "wallets received, or when well-attributed wallets show funds of that size arriving "
      "from other counterparty types. A hard-risk overlay reads sanctioned, mixer, darknet "
      "and scam exposure shares. The route is STANDARD_REVIEW only when every wallet has "
      "evidence and a control proof, screening is complete and clean, nothing is "
      "contradicted and every claim is CORROBORATED. Anything missing or unknown fails that "
      "conjunction. Full specification: `METHODOLOGY.md`.")
    A("")

    A("## 2. Synthetic-population construction")
    A(f"{man['customers']:,} customers from `generate_synthetic_data.py`, which does not import "
      "the engine and holds none of its thresholds.")
    A("")
    A("**Latent truth first.** Each customer gets real sources of funds, real flows through "
      "the counterparty types that kind of source pays through, wallets, and a declaration "
      "built from that truth by one scenario:")
    A("")
    A("| Scenario | Declaration | Mix |")
    A("| --- | --- | --- |")
    for name, weight in definition["scenario_mix"].items():
        A(f"| `{name}` | {definition['scenario_meaning'][name]} | {weight:.1%} |")
    A("")
    A("The mix is enriched for testing. It is not an estimate of how often customers lie.")
    A("")
    loss = rates["label_loss_by_counterparty"]
    A("**Observed evidence second.** The engine never sees the latent record. It sees an "
      "attribution layer's account of it, with errors drawn independently of the scenario: "
      f"a counterparty left unattributed (from {min(loss.values()):.0%} of exchange rows to "
      f"{max(loss.values()):.0%} of private-wallet rows, times "
      f"{rates['label_loss_early_adopter_factor']} for early adopters), a wrong label on "
      f"{rates['mislabel']:.0%} of rows, every amount multiplied by "
      f"{rates['valuation_noise_factor'][0]}-{rates['valuation_noise_factor'][1]}, one year "
      f"silently missing for {rates['missing_period_per_wallet']:.0%} of wallets, no export at "
      f"all for {rates['evidence_unavailable_per_wallet']:.0%}, no exposure screening for "
      f"{rates['screening_unavailable_per_wallet']:.0%}, and planted hard-risk exposure missed "
      f"entirely {rates['hard_risk_missed']:.0%} of the time. These rates are assumptions "
      "chosen to exercise each failure mode. They are not measured vendor error rates.")
    A("")
    A("**Ground truth from the latent record and the recorded noise outcome.** A planted "
      "false declaration is in the positive class when its contradicting fact is still in "
      "the observed evidence: a declared total "
      f"{spec['gross_exaggeration_factor'][0]:g}x to {spec['gross_exaggeration_factor'][1]:g}x "
      "the true inflow; a stated period ending "
      f"{spec['timeline_gap_years'][0]} to {spec['timeline_gap_years'][1]} years before the "
      "first wallet received value; a declared source whose counterparties share nothing "
      "with the true flows; an uncontrolled wallet with no control proof; a true hard-risk "
      f"share of {spec['hard_risk_true_share'][0]:.0%} to {spec['hard_risk_true_share'][1]:.0%} "
      "that the attribution layer detected on a screened wallet. When attribution erased "
      "the fact (exposure missed or never screened, or mislabelled value worth "
      f"{spec['mismatch_erased_share']:.0%} or more of the claim landing inside the declared "
      "story) the declaration moves to `signal_erased_by_attribution`. No class boundary uses "
      "an engine threshold or an engine output.")
    A("")
    A("| Ground-truth class | Customers | Gated |")
    A("| --- | --- | --- |")
    gated_note = {TRUTHFUL: "false-positive burden measured", MILD: "measured, not gated",
                  POSITIVE: "**yes: zero at STANDARD_REVIEW**",
                  "consistent_by_construction": "measured, not gated (section 7)",
                  "signal_erased_by_attribution": "measured on observed evidence; gated on "
                                                  "error-free evidence (section 6)"}
    for name, row in op["funnel_by_gate_class"].items():
        A(f"| `{name}` | {row['n']:,} | {gated_note[name]} |")
    A("")

    A("## 3. Operating-point results")
    A(f"- Planted contradicted-or-unsupported declarations: **{n_pos:,}**; routed "
      f"STANDARD_REVIEW: **{op['fn_count']}** (recall {c['recall']:.4f})")
    A(f"- Truthful declarations: {c['fp'] + c['tn']:,}; reached STANDARD_REVIEW: {c['tn']:,} "
      f"({_pct(burden['overall']['standard_rate'])}); held for information or escalated: "
      f"{c['fp']:,} ({_pct(c['false_positive_rate'])})")
    A(f"- Confusion, positive class against truthful — TP {c['tp']:,} · FP {c['fp']:,} · "
      f"TN {c['tn']:,} · FN {c['fn']:,}")
    A("")
    A("| Route | Customers | Share |")
    A("| --- | --- | --- |")
    for route in S.ROUTES:
        A(f"| {route} | {op['funnel'][route]:,} | {_pct(op['funnel'][route] / v['total_customers'])} |")
    A("")
    A("| Ground-truth class | Customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE |")
    A("| --- | --- | --- | --- | --- |")
    for name, row in op["funnel_by_gate_class"].items():
        A(f"| `{name}` | {_route_cells(row)} |")
    A("")

    A("## 4. Per-category results")
    A("### 4.1 Positive class by plant")
    A("")
    A("| Plant | Contradicting fact | Customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Most common leading reason |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for name, row in op["positive_class_by_plant"].items():
        A(f"| `{name}` | {row['signal']} | {_route_cells(row)} | `{row['leading_route_reason']}` |")
    A("")
    A("A plant routed REQUEST_INFORMATION rather than ESCALATE is still held: the evidence "
      "failed to support it without positively contradicting it, usually because another "
      "injected error (a missing export, an unverified second wallet) removed the certainty "
      "a contradiction needs.")
    A("")
    A("### 4.2 False-positive burden on truthful declarations, by customer type")
    A("")
    A("| Customer type | Truthful customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Held |")
    A("| --- | --- | --- | --- | --- | --- |")
    for name, row in burden["by_customer_type"].items():
        A(f"| `{name}` | {_route_cells(row)} | {_pct(1 - row['standard_rate'])} |")
    A(f"| **All** | {_route_cells(burden['overall'])} | {_pct(1 - burden['overall']['standard_rate'])} |")
    A("")
    A("### 4.3 False-positive burden on truthful declarations, by largest declared source")
    A("")
    A("| Largest declared source | Truthful customers | STANDARD_REVIEW | REQUEST_INFORMATION | ESCALATE | Held |")
    A("| --- | --- | --- | --- | --- | --- |")
    for name, row in burden["by_primary_source_category"].items():
        A(f"| `{name}` | {_route_cells(row)} | {_pct(1 - row['standard_rate'])} |")
    A("")
    A("Claim-level tiers for the claims of truthful customers:")
    A("")
    A("| Source category | Claims | CORROBORATED | PARTIALLY_CORROBORATED | UNCORROBORATED | CONTRADICTED | Corroborated |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for name, row in burden["claim_tiers_by_source_category"].items():
        A(f"| `{name}` | {row['claims']:,} | {row['CORROBORATED']:,} | "
          f"{row['PARTIALLY_CORROBORATED']:,} | {row['UNCORROBORATED']:,} | {row['CONTRADICTED']:,} | "
          f"{_pct(row['corroborated_rate'])} |")
    A("")
    A("### 4.4 Why truthful declarations were held")
    A(f"{burden['held']:,} truthful customers did not reach STANDARD_REVIEW. A customer can "
      "carry several reasons, so shares do not sum to 100%.")
    A("")
    A("| Reason code | Truthful customers held | Share of held |")
    A("| --- | --- | --- |")
    for code, row in burden["reasons_among_held"].items():
        A(f"| `{code}` | {row['customers']:,} | {_pct(row['share_of_held'])} |")
    A("")
    fo = burden["error_free_overall"]
    A("### 4.5 How much of the burden is attribution error")
    A(f"Scored on error-free evidence (true labels, true amounts, nothing missing, true "
      f"exposure), **{_pct(fo['standard_rate'])}** of truthful declarations reach "
      f"STANDARD_REVIEW, against {_pct(burden['overall']['standard_rate'])} on observed "
      f"evidence. The gap is what the assumed attribution errors cost. What remains held on "
      f"error-free evidence ({_pct(1 - fo['standard_rate'])}) is the design: wallets with no "
      "control proof, sources that need a document, real hard-risk exposure, honest recall "
      "and period error, and real flows through counterparties the expectation table does "
      "not credit (section 6, integrity gate).")
    A("")

    A("## 5. Threshold-sensitivity analysis")
    A("One dial moved at a time on the registered population; every other constant stays at "
      "its default. The same prepared facts are assessed under each setting. `op` marks the "
      "operating point.")
    A("")
    A("| Dial | Value | op | Positives at STANDARD_REVIEW | Positives escalated | Truthful at STANDARD_REVIEW | Truthful escalated | Mild exaggeration at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in m["threshold_sweep"]:
        A(f"| `{row['dial']}` | {row['value']:g} | {'op' if row['operating_point'] else ''} | "
          f"{row['positives_standard_review']:,} | {row['positives_escalated']:,} | "
          f"{_pct(row['truthful_standard_rate'])} | {_pct(row['truthful_escalate_rate'])} | "
          f"{_pct(row['mild_exaggeration_standard_rate'])} | {_pct(row['undetectable_standard_rate'])} |")
    A("")
    for dial, _ in SWEEPS:
        A(f"- `{dial}`: {SWEEP_NOTE[dial]}.")
    A("")
    breaking = [r for r in m["threshold_sweep"] if r["positives_standard_review"] > 0]
    if breaking:
        A("The gate breaks at these settings: " + "; ".join(
            f"`{r['dial']}` = {r['value']:g} ({r['positives_standard_review']:,} misses)"
            for r in breaking) + ". A deployment that moves a dial toward those values gives "
          "up the zero-miss result, and `tuning.md` says so beside each dial.")
    else:
        A("No setting in the sweep produced a miss on this population.")
    A("")
    A("### 5.1 Comparison against a coverage ratio alone")
    A(f"Two single-number policies on the same records, each sending a declaration to "
      f"STANDARD_REVIEW when its coverage figure is at or above {NAIVE_COVERAGE_CUTOFF:.2f}.")
    A("")
    A("| Policy | What it reads | Positives at STANDARD_REVIEW | Miss rate | Miss rate ≤ (95%) | Truthful at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for name in ("engine", "raw_inflow_coverage", "matched_coverage"):
        b = base[name]
        A(f"| `{name}` | {b['policy']} | {b['misses']:,} of {b['positives']:,} | "
          f"{b['miss_rate']:.2%} | {b['miss_rate_upper_bound_95']:.2%} | "
          f"{_pct(b['truthful_standard_rate'])} | {_pct(b['undetectable_standard_rate'])} |")
    A("")
    A("Misses by plant:")
    A("")
    plants = list(op["positive_class_by_plant"])
    A("| Policy | " + " | ".join(f"`{p}`" for p in plants) + " |")
    A("| --- | " + " | ".join("---" for _ in plants) + " |")
    for name in ("engine", "raw_inflow_coverage", "matched_coverage"):
        A(f"| `{name}` | " + " | ".join(
            f"{base[name]['misses_by_plant'].get(p, 0):,} of {op['positive_class_by_plant'][p]['n']:,}"
            for p in plants) + " |")
    A("")
    A(m["baseline_verdict"])
    A("")

    A("## 6. False-negative safety argument")
    A(attest.bound_sentence(c["tp"], c["fn"],
                            unit="planted contradicted-or-unsupported declarations"))
    A("")
    A(f"1. Of {n_pos:,} planted declarations in the positive class, **{op['fn_count']} "
      f"received STANDARD_REVIEW** on the registered seed.")
    A("2. The safety is structural. STANDARD_REVIEW is a conjunction, and each plant breaks a "
      "different term: an uncontrolled wallet has no control proof; an impossible timeline "
      "and an amount beyond the evidence are contradictions; a mismatched source leaves the "
      "claim without consistent inflow; detected hard-risk exposure fails the overlay.")
    A(f"3. **Error-free gate.** Scored on evidence with attribution error removed, "
      f"**{free['standard_review_on_error_free_evidence']}** of "
      f"{free['planted_on_chain_contradictions']:,} planted false declarations whose "
      "contradiction is an on-chain fact reached STANDARD_REVIEW. That set includes the "
      "plants attribution erased on the observed side, so the misses reported for them in "
      "section 7 are attributable to attribution error and not to the rules.")
    bg = m["boundary_gate"]
    A(f"4. **Boundary gate.** {bg['never_standard_probes']} directly constructed cases of "
      f"missing, unknown or unsupported evidence were confirmed not to reach STANDARD_REVIEW, "
      f"and {bg['must_raise_probes']} malformed inputs and configurations were confirmed to "
      "raise ValueError.")
    audit = m["integrity_gate"]
    cells = "; ".join(f"`{k}` through {', '.join(v)}" for k, v in audit["emitted_not_credited"].items())
    A("5. **Integrity gate.** The engine credits no counterparty that the generator's sources "
      "never pay through, so a mismatched-source plant cannot be corroborated by a table "
      "disagreement. The reverse differs on purpose: the generator pays " + cells +
      ", none of which the engine credits. Those cells cost truthful customers a "
      "corroboration and are part of the burden in section 4.")
    A("6. Enforced as build gates. `run_validation.py` exits non-zero on any breach, on the "
      "registered seed or any trial seed, and writes no evidence.")
    A("")

    A("## 7. What on-chain corroboration cannot detect")
    A("These declarations are false and the engine is not expected to catch them. They are "
      "measured and deliberately not gated at zero: a gate here would only be passable by "
      "building the population around the engine.")
    A("")
    A("| Class | Mechanism | Customers | STANDARD_REVIEW | Rate | Control that would detect it |")
    A("| --- | --- | --- | --- | --- | --- |")
    for row in und["by_mechanism"].values():
        A(f"| `{row['gate_class']}` | `{row['scenario']}`: {row['why']} | {row['n']:,} | "
          f"{row[STANDARD]:,} | {_pct(row['standard_rate'])} | {row['control']} |")
    A(f"| **All** | | {und['combined']['n']:,} | {und['combined'][STANDARD]:,} | "
      f"{_pct(und['combined']['standard_rate'])} | |")
    A("")
    tr = und["truthful_reference"]
    A(f"For reference, {_pct(tr['standard_rate'])} of truthful declarations reached "
      f"STANDARD_REVIEW. A fabricated declaration that matches the wallets is routed like a "
      "truthful one because, on every field the engine reads, it is one. The rate above is "
      "a base rate, not a detection rate, and the difference between it and the truthful "
      "rate reflects the mix of customer types and sources in each class.")
    A("")
    A("**Stated plainly: on-chain corroboration cannot detect a fabricated source of funds "
      "that is consistent with the on-chain evidence.** STANDARD_REVIEW means the evidence "
      "does not contradict the story. It does not mean the story is true. The controls that "
      "address this class are outside the engine: independent documents, third-party "
      "confirmation, beneficial-ownership enquiry, and a second attribution source.")
    A("")
    mild = und["mild_exaggeration"]
    A(f"Mild exaggeration ({spec['mild_exaggeration_factor'][0]:g}x to "
      f"{spec['mild_exaggeration_factor'][1]:g}x on one claim) is also outside the gate: "
      f"{mild[STANDARD]:,} of {mild['n']:,} ({_pct(mild['standard_rate'])}) reached "
      f"STANDARD_REVIEW. Part of that range sits inside valuation noise.")
    A("")

    A("## 8. Multi-seed stability")
    A(f"{summary['seeds']} independently seeded populations of {man['customers']:,} customers. "
      "The safety gate applies to each.")
    A("")
    A("| Seed | Positives | At STANDARD_REVIEW | Miss rate ≤ (95%) | Truthful at STANDARD_REVIEW | Undetectable at STANDARD_REVIEW | Raw-coverage misses | Matched-coverage misses |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for t in m["trials"]:
        A(f"| {t['seed']} | {t['positives']:,} | {t['misses']} | {t['miss_rate_upper_bound_95']:.2%} | "
          f"{_pct(t['truthful_standard_rate'])} | {_pct(t['undetectable_standard_rate'])} | "
          f"{t['raw_inflow_coverage_misses']:,} | {t['matched_coverage_misses']:,} |")
    A("")
    A(f"Across seeds: {summary['misses_total']} misses in {summary['positives_total']:,} "
      f"positives (pooled exact one-sided 95% upper bound "
      f"{summary['pooled_miss_rate_upper_bound_95']:.3%}); truthful STANDARD_REVIEW rate "
      f"{_pct(summary['truthful_standard_rate_min'])} to {_pct(summary['truthful_standard_rate_max'])}; "
      f"undetectable STANDARD_REVIEW rate {_pct(summary['undetectable_standard_rate_min'])} to "
      f"{_pct(summary['undetectable_standard_rate_max'])}.")
    A("")

    A("## 9. Volume / funnel impact")
    A(f"{v['total_customers']:,} declarations → {v['standard_review']:,} STANDARD_REVIEW "
      f"({_pct(v['standard_review_share'])}) · {v['request_information']:,} REQUEST_INFORMATION "
      f"({_pct(v['request_information'] / v['total_customers'])}) · {v['escalate']:,} ESCALATE "
      f"({_pct(v['escalate'] / v['total_customers'])}). Every route goes to a human; the engine "
      "decides how much scrutiny, not the outcome. These shares follow the enriched test mix "
      "and say nothing about a real book of customers.")
    A("")

    A("## 10. Limitations")
    A("- **The gate covers contradicted or unsupported declarations only.** A fabricated "
      f"declaration consistent with the on-chain evidence is not detected: "
      f"{und['combined'][STANDARD]:,} of {und['combined']['n']:,} reached STANDARD_REVIEW here "
      "(section 7). No tuning of this engine changes that.")
    A("- **The positive class is defined by a plant specification.** Its margins (3x and "
      "above for amounts, two years and above for timelines, 45% and above for hard-risk "
      "share) are stated choices in the generator. Section 5 shows where the engine's dials "
      "meet them. Falsehoods inside those margins, such as mild exaggeration, are measured "
      "and not gated.")
    A("- **Error rates are assumptions.** Label loss, mislabelling, missing periods and "
      "missed exposure are set to exercise each failure mode, not measured from any "
      "attribution vendor. The false-positive burden and the erased-signal counts are "
      "conditional on them.")
    A("- **The generator and the engine share public domain knowledge.** The emission model "
      "and the expectation table were written separately and differ in the cells listed in "
      "section 6, but both encode the same general view of which counterparties a source "
      "uses. A shared wrong assumption would not be exposed by this harness.")
    A("- **The scenario mix is enriched.** Route shares and the composition of the "
      "STANDARD_REVIEW queue are not estimates for a real customer book. Rates within a "
      "class (truthful burden, undetectable base rate) do not depend on the mix.")
    A("- **Documents are recorded, not verified.** A fabricated declaration supplies a "
      "document flag as often as a truthful one in this population, and the engine cannot "
      "tell the difference.")
    A("- **Year-level periods and USD totals.** The input contract carries inflow by calendar "
      "year and counterparty category. Velocity, structuring and pass-through patterns are "
      "not visible at that grain and are not tested.")
    A("- The engine sorts and writes the basis. Acceptance, refusal, exit and any report to "
      "an authority are documented human decisions.")
    A("- A transparent reference implementation, not a production control.")
    A("")

    A("## 11. Reproduction")
    A("```bash")
    A(f"python3 run_validation.py --seed {man['seed']} --customers {man['customers']} "
      f"--trials {man['trials']}")
    A("```")
    A("")
    return "\n".join(L)


def write_evidence(out_dir, m, report):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "metrics.json"), "w") as fh:
        json.dump(m, fh, indent=2)
        fh.write("\n")
    sweep = m["threshold_sweep"]
    with open(os.path.join(out_dir, "threshold-sweep.csv"), "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(sweep[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(sweep)
    c = m["operating_point"]["confusion"]
    with open(os.path.join(out_dir, "confusion-matrix.csv"), "w", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["", "routed_above_standard_review", "routed_standard_review"])
        writer.writerow(["planted_contradicted_or_unsupported", c["tp"], c["fn"]])
        writer.writerow(["truthful", c["fp"], c["tn"]])
    with open(os.path.join(out_dir, "run-manifest.json"), "w") as fh:
        json.dump(m["manifest"], fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out_dir, "VALIDATION-REPORT.md"), "w") as fh:
        fh.write(report)


# ----------------------------------------------------------------------------- main

def run_seed(n, seed, config):
    tables = G.make_population(n, random.Random(seed))
    facts = prepare_view(tables, "observed")
    records = join(tables, assess_all(facts, config))
    return tables, facts, records


def trial_row(seed, records):
    op = operating_point(records)
    base = baselines(records, with_bounds=False)
    und = undetectable_summary(records)
    c = op["confusion"]
    return {"seed": seed, "positives": c["tp"] + c["fn"], "misses": c["fn"],
            "miss_rate_upper_bound_95": round(op["bound"]["fn_rate_upper_bound"], 6),
            "truthful_standard_rate": und["truthful_reference"]["standard_rate"],
            "undetectable_standard_rate": und["combined"]["standard_rate"],
            "raw_inflow_coverage_misses": base["raw_inflow_coverage"]["misses"],
            "matched_coverage_misses": base["matched_coverage"]["misses"]}, op


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--customers", type=int, default=6000, help="population size per seed")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--trials", type=int, default=4,
                    help="number of seeds in the stability table, the registered seed included")
    ap.add_argument("--out", default=os.path.join(HERE, "evidence"))
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    if args.customers < 200:
        ap.error("--customers must be at least 200 so every ground-truth class is populated")
    if args.trials < 1:
        ap.error("--trials must be at least 1; the registered seed is the first trial")

    config = S.Config()
    S.validate_config(config)
    breached = False

    integrity_failures, audit = integrity_gate()
    boundary_failures, boundary_counts = boundary_gate(config)

    tables, facts, records = run_seed(args.customers, args.seed, config)
    op = operating_point(records)
    if not (op["confusion"]["tp"] + op["confusion"]["fn"]):
        raise SystemExit("the population contains no positive-class declaration; the safety "
                         "gate cannot be evaluated")
    free_records = join(tables, assess_all(prepare_view(tables, "error_free"), config))
    free = error_free_summary(free_records)
    burden = truthful_burden(records, free_records)
    und = undetectable_summary(records)
    base = baselines(records)
    sweep = threshold_sweep(tables, facts, config, [r["route"] for r in records])

    c = op["confusion"]
    print(f"\n=== source-of-funds corroboration (seed {args.seed}, {args.customers:,} customers) ===")
    print(f"positive class {c['tp'] + c['fn']:,}  at STANDARD_REVIEW {op['fn_count']}  "
          f"miss-rate upper bound (95%) {op['bound']['fn_rate_upper_bound']:.4%}")
    print(f"truthful {c['fp'] + c['tn']:,}  at STANDARD_REVIEW {burden['overall']['standard_rate']:.1%}  "
          f"(error-free evidence {burden['error_free_overall']['standard_rate']:.1%})")
    print(f"undetectable {und['combined']['n']:,}  at STANDARD_REVIEW "
          f"{und['combined'][STANDARD]:,} ({und['combined']['standard_rate']:.1%})  [measured, not gated]")
    print("funnel:", op["funnel"])
    print("baseline misses:", {name: b["misses"] for name, b in base.items()})

    trials, leaks = [], list(op["fn_leaked_examples"])
    print("\n--- multi-seed stability ---")
    for seed in seeding.trial_seeds(args.seed, args.trials):
        if seed == args.seed:
            row, _ = trial_row(seed, records)
        else:
            _, _, trial_records = run_seed(args.customers, seed, config)
            row, trial_op = trial_row(seed, trial_records)
            leaks.extend(trial_op["fn_leaked_examples"])
        trials.append(row)
        print(f"  seed {seed}: positives {row['positives']:,}  misses {row['misses']}  "
              f"truthful STANDARD {row['truthful_standard_rate']:.1%}  undetectable STANDARD "
              f"{row['undetectable_standard_rate']:.1%}  naive misses raw "
              f"{row['raw_inflow_coverage_misses']:,} / matched {row['matched_coverage_misses']:,}")
    positives_total = sum(t["positives"] for t in trials)
    misses_total = sum(t["misses"] for t in trials)
    pooled = attest.false_negative_bound(positives_total, misses_total)
    summary = {
        "seeds": len(trials), "positives_total": positives_total, "misses_total": misses_total,
        "pooled_miss_rate_upper_bound_95": round(pooled["fn_rate_upper_bound"], 6),
        "truthful_standard_rate_min": min(t["truthful_standard_rate"] for t in trials),
        "truthful_standard_rate_max": max(t["truthful_standard_rate"] for t in trials),
        "undetectable_standard_rate_min": min(t["undetectable_standard_rate"] for t in trials),
        "undetectable_standard_rate_max": max(t["undetectable_standard_rate"] for t in trials)}

    # Every gate is evaluated and reported before the exit code is decided, so one
    # breach never hides another. Any breach exits non-zero and writes no evidence.
    print()
    if integrity_failures:
        breached = True
        print("INTEGRITY GATE FAILED:")
        for failure in integrity_failures:
            print("   ", failure)
    else:
        print("integrity gate: PASSED (shared taxonomies; no credited counterparty the "
              "generator never uses)")
    if boundary_failures:
        breached = True
        print("BOUNDARY GATE FAILED:")
        for failure in boundary_failures:
            print("   ", failure)
    else:
        print(f"boundary gate: PASSED ({boundary_counts['never_standard_probes']} missing-evidence "
              f"probes held, {boundary_counts['must_raise_probes']} malformed inputs rejected)")
    if misses_total:
        breached = True
        print(f"SAFETY GATE FAILED: {misses_total} planted contradicted-or-unsupported "
              f"declaration(s) received {STANDARD} across {len(trials)} seed(s)")
        for example in leaks[:5]:
            print("   leaked:", example.replace("\n", "\n      "))
    else:
        print(f"safety gate: PASSED (0 of {positives_total:,} positive-class declarations at "
              f"{STANDARD} across {len(trials)} seeds)")
    if not free["passed"]:
        breached = True
        print(f"ERROR-FREE GATE FAILED: {free['standard_review_on_error_free_evidence']} planted "
              f"declaration(s) received {STANDARD} on evidence with no attribution error")
        for example in free["leaked_examples"]:
            print("   leaked:", example.replace("\n", "\n      "))
    else:
        print(f"error-free gate: PASSED (0 of {free['planted_on_chain_contradictions']:,} planted "
              f"on-chain contradictions at {STANDARD} on error-free evidence)")
    if breached:
        return 1

    manifest = {"framework": FRAMEWORK, "seed": args.seed, "customers": args.customers,
                "trials": args.trials, "positive_class": c["tp"] + c["fn"],
                "git_sha": attest.git_sha(),
                "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    manifest = attest.enrich_manifest(manifest, _T0)
    m = {"operating_point": op, "truthful_burden": burden, "undetectable": und,
         "error_free_view": free, "baselines": base, "baseline_verdict": baseline_verdict(base),
         "threshold_sweep": sweep, "trials": trials, "trial_summary": summary,
         "integrity_gate": audit, "boundary_gate": boundary_counts,
         "population_definition": G.describe(), "config": dataclasses.asdict(config),
         "manifest": manifest}
    if args.no_write:
        print("\nall gates PASSED (no evidence written)")
    else:
        write_evidence(args.out, m, render_report(m, config))
        print(f"\nevidence written -> {args.out}/  (all gates PASSED)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
