"""
Validation harness for the on-chain KYT address-risk framework.

Runs the deterministic scorer over two seeded synthetic populations, computes the
asymmetric-error metrics, and writes the evidence pack. Numbers are emitted here,
not hand-written.

  constructed population   `generate_synthetic_data.py`. Each group is built around
                           a disposition outcome, so it tests that the rules are
                           implemented as written. Gate: zero misses, recall floor
                           1.0.
  stress population        `stress_population.py`. Ground truth comes from a latent
                           flow model; the features the engine sees come from an
                           attribution layer with injected error. Misses caused by
                           wrong inputs are expected and reported. Gate: the engine
                           must not auto-clear any truly tainted address when scored
                           on its error-free features, so every miss is attributable
                           to an injected observation error.

Both gates are BUILD GATES: the harness exits non-zero when either is breached.

The stress comparison against a bare exposure cutoff is repeated on six fixed run
seeds: TUNING_SEEDS, the only seeds the redesign attempt was designed on, and
HELD_OUT_SEEDS. The redesign test re-ranks the engine's own inputs on some seeds and
scores the ranking on a seed it never saw, to measure whether any rule over those
inputs could beat the cutoff. All of it is emitted; none of it changes a disposition.

Usage:
    python3 run_validation.py
    python3 run_validation.py --addresses 200000
    python3 run_validation.py --stress-addresses 100000
    python3 run_validation.py --trials 5
"""
from __future__ import annotations

import argparse
import bisect
import csv
import dataclasses
import datetime
import json
import os
import random
import subprocess
import time
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from _lib import attest, metrics  # noqa: E402
from _lib.graph import address_exposure  # noqa: E402
import scorer as S  # noqa: E402
import generate_synthetic_data as G  # noqa: E402
import stress_population as SP  # noqa: E402

_T0 = time.time()   # wall-clock provenance for the evidence manifest

FN_RECALL_FLOOR = 1.0
SWEEP_THRESHOLDS = [0.0, 0.02, 0.04, 0.06, 0.10, 0.15, 0.20, 0.30, 0.40, 0.60]
FP_CATEGORIES = ["benign_category", "broken_intermediary", "de_minimis",
                 "diluted_distant", "ambiguous_residual"]

# The naive single-cutoff baseline: send to review when exposure is at or above this,
# clear otherwise. No named causes, no hop limit, no commingling logic.
NAIVE_EXPOSURE_CUTOFF = 0.04
STRESS_ADDRESSES_DEFAULT = 20000
STRESS_SEED_OFFSET = 1_000_003   # stress stream is independent of the constructed one
# Miss-cause buckets beyond the single injected errors in SP.ERROR_TYPES.
CAUSE_SEVERAL = "several_errors_each_sufficient"
CAUSE_COMBINATION = "errors_in_combination"

# Six fixed run seeds for the stress head-to-head, whatever --seed is. The redesign
# attempt looked at the tuning seeds only; the held-out seeds were first scored after
# this harness was fixed.
TUNING_SEEDS = (42, 43, 44)
HELD_OUT_SEEDS = (45, 46, 47)

# Clause audit rows: the scorer's cause codes in firing order, with rule 5 split into
# its two triggers so the hop limit can be counted on its own.
AUDIT_CAUSES = (
    ("benign_category", "clear", "label has severity 0"),
    ("broken_intermediary", "clear", "commingling flag set"),
    ("de_minimis", "clear", "value share under the de-minimis fraction"),
    ("exposure_under_floor", "clear", "exposure under the dilution floor"),
    ("beyond_hop_limit", "clear", "observed distance past the hop limit, exposure at or "
                                  "above the floor"),
    ("distance_not_published", "keep", "no published distance; held for review"),
    ("material_exposure", "keep", "exposure at or above the escalation floor"),
    ("residual_exposure", "keep", "left open for analyst review"),
)

# Redesign test: value-share band edges, and the prior that shrinks a cell's truly
# tainted rate so a near-empty cell cannot rank first by chance. Fixed on the tuning
# seeds before the held-out seeds were scored.
RERANK_SHARE_BANDS = (0.02, 0.04, 0.06, 0.08, 0.10, 0.125, 0.15, 0.1875, 0.25, 0.3125,
                      0.40, 0.60)
RERANK_PRIOR_TAINTED = 0.5
RERANK_PRIOR_ADDRESSES = 10
RERANK_ARMS = (
    ("serious_labels", "Serious labels re-ranked; every other label left to the cutoff"),
    ("all_labels", "Every label re-ranked"),
)
ROLE_LABEL = {"tuning": "tuning", "held_out": "held out",
              "tuning_left_out": "tuning, left out"}
RERANK_COUNTS = ("misses", "human_reviewed", "serious_label_reviews", "grey_label_reviews",
                 "benign_or_absent_label_reviews")


def _label_class(label):
    """Class of an OBSERVED label, in the stress taxonomy's vocabulary."""
    if label in SP.SERIOUS:
        return "serious"
    return "grey" if label in SP.GREY else "benign_or_absent"


def _hops(v):
    return None if v in ("", None) else int(v)


def generate(n, seed):
    return G.make_addresses(n, random.Random(seed))


def score_population(rows, config):
    records = []
    for r in rows:
        a = S.AddressAlert(address=r["address_id"], top_category=r["top_category"],
                           exposure=float(r["exposure"]), hops=_hops(r["hops"]),
                           amount_fraction=float(r["amount_fraction"]),
                           via_breaker=bool(int(r["via_breaker"])), direction=r["direction"])
        d = S.score_address(a, config)
        records.append({"label": int(r["label"]), "fp_category": r["fp_category"],
                        "decision": d.decision, "priority": d.priority,
                        "risk": d.risk, "reason": d.reason})
    return records


def operating_point(records):
    y_true = [r["label"] for r in records]
    y_pred = [0 if r["decision"] == "AUTO_CLEAR" else 1 for r in records]
    conf = metrics.confusion(y_true, y_pred)
    funnel = {"AUTO_CLEAR": 0, "ANALYST_REVIEW": 0, "ESCALATE": 0}
    priorities = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for r in records:
        funnel[r["decision"]] += 1
        if r["decision"] == "ANALYST_REVIEW":
            priorities[r["priority"]] += 1
    cats = {}
    for r in records:
        if r["label"] == 1:
            continue
        c = cats.setdefault(r["fp_category"], {"total": 0, "auto_cleared": 0})
        c["total"] += 1
        if r["decision"] == "AUTO_CLEAR":
            c["auto_cleared"] += 1
    for c in cats.values():
        c["clear_rate"] = round(c["auto_cleared"] / c["total"], 4) if c["total"] else 0.0
    leaked = [r for r in records if r["label"] == 1 and r["decision"] == "AUTO_CLEAR"]
    total = len(records)
    reviewed = funnel["ANALYST_REVIEW"] + funnel["ESCALATE"]
    return {"confusion": conf.as_dict(), "funnel": funnel, "review_priorities": priorities,
            "per_category_clear_rate": cats, "fn_count": conf.fn,
            "fn_leaked_examples": [r["reason"] for r in leaked[:5]],
            "volume": {"total_addresses": total, "auto_cleared": funnel["AUTO_CLEAR"],
                       "human_reviewed": reviewed,
                       "human_workload_reduction": round(1 - reviewed / total, 4) if total else 0.0}}


def threshold_sweep(records):
    n_true = sum(r["label"] for r in records)
    n_fp = len(records) - n_true
    rows = []
    for t in SWEEP_THRESHOLDS:
        fp_cleared = sum(1 for r in records if r["label"] == 0 and r["risk"] <= t)
        fn_leaked = sum(1 for r in records if r["label"] == 1 and r["risk"] <= t)
        rows.append({"threshold": t, "fp_cleared": fp_cleared,
                     "fp_clear_rate": round(fp_cleared / n_fp, 4) if n_fp else 0.0,
                     "fn_leaked": fn_leaked,
                     "recall": round(1 - fn_leaked / n_true, 4) if n_true else 1.0})
    return rows


def constructed_baseline(records):
    """The naive exposure cutoff applied to the CONSTRUCTED population.

    Reported so the report can state, from computed numbers, whether that population
    is able to tell the rule set apart from a bare cutoff."""
    n_fp = sum(1 for r in records if r["label"] == 0)
    fp_cleared = fn_leaked = agree = 0
    for r in records:
        naive_clear = r["risk"] < NAIVE_EXPOSURE_CUTOFF
        if naive_clear == (r["decision"] == "AUTO_CLEAR"):
            agree += 1
        if naive_clear:
            if r["label"] == 1:
                fn_leaked += 1
            else:
                fp_cleared += 1
    return {"cutoff": NAIVE_EXPOSURE_CUTOFF, "fp_cleared": fp_cleared,
            "fp_clear_rate": round(fp_cleared / n_fp, 4) if n_fp else 0.0,
            "fn_leaked": fn_leaked, "same_decision_as_rule_set": agree,
            "addresses": len(records)}


# ---------------------------------------------------------------- stress population

def view_features(view):
    """Run the analytics layer over one attribution view and return engine features.

    `stress_population` supplies the path as the attribution layer reports it; this
    is the same `_lib/graph` propagation and the same severity table the constructed
    population uses. A feed that publishes no hop distance cannot have a distance
    decay applied to it, so that view carries severity x value share with no decay
    and a null distance."""
    shares = view["shares"]
    n = len(shares)
    nodes = ["S"] + ["n%d" % i for i in range(1, n)] + ["T"]
    breaker = view["breaker_index"]
    breakers = {nodes[breaker]} if breaker is not None else frozenset()
    edges = [(nodes[i], nodes[i + 1], shares[i]) for i in range(n)]
    published = view["distance_published"]
    ex = address_exposure(edges, {"S": S.CATEGORY_SEVERITY[view["category"]]}, "T",
                          breakers=breakers, hop_decay=G.HOP_DECAY if published else 1.0)
    amount = 1.0
    for share in shares:
        amount *= share
    return {"top_category": view["category"], "exposure": ex["exposure"],
            "hops": ex["hops"] if published else None, "amount_fraction": amount,
            "via_breaker": ex["via_breaker"], "direction": view["direction"]}


def score_features(features, config):
    return S.score_address(S.AddressAlert(address="0xSTRESS", **features), config)


def _policy_summary(n_tainted, misses, reviewed, tainted_reviewed, total):
    b = attest.false_negative_bound(n_tainted, misses)
    return {"misses": misses, "recall": round(1 - misses / n_tainted, 4),
            "fn_rate_upper_bound_95": round(b["fn_rate_upper_bound"], 6),
            "recall_lower_bound_95": round(b["recall_lower_bound"], 6),
            "human_reviewed": reviewed,
            "review_share": round(reviewed / total, 4),
            "tainted_per_100_reviewed": round(100 * tainted_reviewed / reviewed, 2) if reviewed else 0.0}


def head_to_head_verdict(rule, naive, subject="The rule set", where="on this population"):
    """The comparison in plain words, chosen from the computed counts. Returns
    (code, sentence). A false negative outweighs review cost in this framework's
    error posture, so more misses is a loss whatever the volume does."""
    rm, nm = rule["misses"], naive["misses"]
    rv, nv = rule["human_reviewed"], naive["human_reviewed"]
    counts = f"({rm:,} against {nm:,} misses; {rv:,} against {nv:,} addresses to a human)"
    if rm > nm:
        volume = ("and sends more addresses to a human" if rv > nv else
                  "while sending fewer addresses to a human" if rv < nv else
                  "at the same review volume")
        return ("does_not_beat",
                f"**{subject} does not beat the naive cutoff {where}.** It "
                f"misses more truly tainted addresses {volume} {counts}.")
    if rm == nm:
        if rv < nv:
            return ("matches_misses_fewer_reviews",
                    f"{subject} matches the naive cutoff on misses and sends fewer "
                    f"addresses to a human {counts}. Lower review volume is its only "
                    f"advantage {where}.")
        if rv == nv:
            return ("indistinguishable",
                    f"**{subject} does not beat the naive cutoff {where}.** "
                    f"The two are indistinguishable {counts}.")
        return ("does_not_beat",
                f"**{subject} does not beat the naive cutoff {where}.** It "
                f"misses the same number of truly tainted addresses and sends more to a "
                f"human {counts}.")
    if rv <= nv:
        return ("beats",
                f"{subject} beats the naive cutoff {where}: fewer misses "
                f"with no more review volume {counts}.")
    return ("trade",
            f"{subject} misses fewer truly tainted addresses than the naive cutoff {where} but "
            f"sends more addresses to a human {counts}: {rv - nv:,} additional reviews for "
            f"{nm - rm:,} fewer misses, about {(rv - nv) / (nm - rm):.0f} reviews per "
            "avoided miss. That is a trade, not a clean win.")


def audit_cause(disposition, features, config):
    """The scorer's cause code, with rule 5 split into its two triggers."""
    if disposition.cause != "diluted_distant":
        return disposition.cause
    return ("exposure_under_floor" if features["exposure"] < config.dilution_floor
            else "beyond_hop_limit")


def run_stress(n, seed, config):
    """Score the stress population on its observed and its error-free features.

    Returns (summary, unattributable, cases). `unattributable` lists truly tainted
    addresses the engine auto-cleared on error-free features; a non-empty list fails
    the build. `cases` is one compact tuple per address for the redesign test:
    (truly tainted, observed label, commingling flag, observed distance or -1,
    observed value share, kept by the naive cutoff).
    """
    stress_seed = seed + STRESS_SEED_OFFSET
    rows = SP.make_population(n, random.Random(stress_seed))
    funnels = {"observed": {"AUTO_CLEAR": 0, "ANALYST_REVIEW": 0, "ESCALATE": 0},
               "error_free": {"AUTO_CLEAR": 0, "ANALYST_REVIEW": 0, "ESCALATE": 0}}
    priorities = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    strata = {name: {"total": 0, "AUTO_CLEAR": 0, "ANALYST_REVIEW": 0, "ESCALATE": 0,
                     "auto_cleared_error_free": 0} for name in SP.STRATA}
    injected = {name: {"addresses": 0, "truly_tainted": 0} for name in SP.ERROR_TYPES}
    causes = {name: 0 for name in SP.ERROR_TYPES + (CAUSE_SEVERAL, CAUSE_COMBINATION)}
    tally = {key: 0 for key in (
        "tainted", "rule_obs_miss", "rule_obs_tainted_reviewed", "rule_true_tainted_reviewed",
        "naive_obs_miss", "naive_obs_reviewed", "naive_obs_tainted_reviewed",
        "naive_true_miss", "naive_true_reviewed", "naive_true_tainted_reviewed",
        "rule_clear_naive_keep", "rule_clear_naive_keep_tainted",
        "rule_clear_naive_keep_beyond_hop_limit",
        "rule_keep_naive_clear", "rule_keep_naive_clear_tainted",
        "rule_keep_naive_clear_no_distance",
        "relaxed_miss", "relaxed_reviewed", "relaxed_tainted_reviewed")}
    unattributable = []
    # The rule set with the hop limit moved out to the trace horizon, so rule 5 can no
    # longer clear on distance alone. Reported as a sensitivity, never as the engine.
    horizon = SP.describe()["trace_horizon"]
    relaxed = dataclasses.replace(config, max_actionable_hops=horizon)
    audit = {name: {"decision": decision, "addresses": 0, "truly_tainted": 0,
                    "cutoff_decides_otherwise": 0, "truly_tainted_among_those": 0}
             for name, decision, _ in AUDIT_CAUSES}
    material_share = SP.describe()["material_share"]
    zero = {kind: {"addresses": 0, "truly_tainted": 0, "with_material_value_share": 0,
                   "truly_tainted_with_material_value_share": 0}
            for kind in ("benign_or_absent_label", "commingling_flag")}
    cases = []

    for r in rows:
        true_f = view_features(SP.attribution_view(r, ()))
        obs_f = view_features(SP.attribution_view(r))
        true_d = score_features(true_f, config)
        obs_d = score_features(obs_f, config)
        tainted = r["truly_tainted"]
        rule_clear = obs_d.decision == "AUTO_CLEAR"
        naive_keep = obs_f["exposure"] >= NAIVE_EXPOSURE_CUTOFF
        naive_true_keep = true_f["exposure"] >= NAIVE_EXPOSURE_CUTOFF

        relaxed_keep = score_features(obs_f, relaxed).decision != "AUTO_CLEAR"
        tally["relaxed_reviewed"] += relaxed_keep
        entry = audit[audit_cause(obs_d, obs_f, config)]
        entry["addresses"] += 1
        entry["truly_tainted"] += tainted
        if rule_clear == naive_keep:     # the cutoff makes the opposite decision
            entry["cutoff_decides_otherwise"] += 1
            entry["truly_tainted_among_those"] += tainted
        if obs_f["exposure"] <= 0.0:
            kind = ("benign_or_absent_label"
                    if S.CATEGORY_SEVERITY[obs_f["top_category"]] <= 0.0 else "commingling_flag")
            zero[kind]["addresses"] += 1
            zero[kind]["truly_tainted"] += tainted
            if obs_f["amount_fraction"] >= material_share:
                zero[kind]["with_material_value_share"] += 1
                zero[kind]["truly_tainted_with_material_value_share"] += tainted
        cases.append((tainted, obs_f["top_category"], obs_f["via_breaker"],
                      -1 if obs_f["hops"] is None else obs_f["hops"],
                      obs_f["amount_fraction"], naive_keep))

        funnels["observed"][obs_d.decision] += 1
        funnels["error_free"][true_d.decision] += 1
        if obs_d.decision == "ANALYST_REVIEW":
            priorities[obs_d.priority] += 1
        st = strata[r["stratum"]]
        st["total"] += 1
        st[obs_d.decision] += 1
        if true_d.decision == "AUTO_CLEAR":
            st["auto_cleared_error_free"] += 1
        for name in r["errors"]:
            injected[name]["addresses"] += 1
            if tainted:
                injected[name]["truly_tainted"] += 1

        tally["naive_obs_reviewed"] += naive_keep
        tally["naive_true_reviewed"] += naive_true_keep
        if rule_clear and naive_keep:
            tally["rule_clear_naive_keep"] += 1
            tally["rule_clear_naive_keep_tainted"] += tainted
            if obs_f["hops"] is not None and obs_f["hops"] > config.max_actionable_hops:
                tally["rule_clear_naive_keep_beyond_hop_limit"] += 1
        elif not rule_clear and not naive_keep:
            tally["rule_keep_naive_clear"] += 1
            tally["rule_keep_naive_clear_tainted"] += tainted
            if obs_f["hops"] is None:
                tally["rule_keep_naive_clear_no_distance"] += 1

        if not tainted:
            continue
        tally["tainted"] += 1
        tally["relaxed_miss"] += not relaxed_keep
        tally["relaxed_tainted_reviewed"] += relaxed_keep
        tally["rule_obs_tainted_reviewed"] += not rule_clear
        tally["naive_obs_miss"] += not naive_keep
        tally["naive_obs_tainted_reviewed"] += naive_keep
        tally["naive_true_miss"] += not naive_true_keep
        tally["naive_true_tainted_reviewed"] += naive_true_keep
        if true_d.decision == "AUTO_CLEAR":
            # The structural gate: no injected error is needed to explain this clear.
            unattributable.append(
                f"{r['address_id']} ({r['source_category']}, true share "
                f"{r['true_illicit_share']:.3f}, true distance {r['true_hops']}) — "
                f"{true_d.reason}")
        else:
            tally["rule_true_tainted_reviewed"] += 1
        if not rule_clear:
            continue
        tally["rule_obs_miss"] += 1
        if true_d.decision == "AUTO_CLEAR":
            continue   # not attributable to an observation error; already recorded
        # Attribute the miss: apply each injected error alone to the error-free view.
        sufficient = [name for name in SP.ERROR_TYPES if name in r["errors"] and
                      score_features(view_features(SP.attribution_view(r, (name,))),
                                     config).decision == "AUTO_CLEAR"]
        if len(sufficient) == 1:
            causes[sufficient[0]] += 1
        elif sufficient:
            causes[CAUSE_SEVERAL] += 1
        else:
            causes[CAUSE_COMBINATION] += 1

    total = len(rows)
    n_t = tally["tainted"]
    if n_t == 0:
        raise SystemExit("stress population contains no truly tainted address — the "
                         "structural gate cannot be evaluated; raise --stress-addresses")
    reviewed = {k: f["ANALYST_REVIEW"] + f["ESCALATE"] for k, f in funnels.items()}
    rule_obs = _policy_summary(n_t, tally["rule_obs_miss"], reviewed["observed"],
                               tally["rule_obs_tainted_reviewed"], total)
    rule_true = _policy_summary(n_t, len(unattributable), reviewed["error_free"],
                                tally["rule_true_tainted_reviewed"], total)
    naive_obs = _policy_summary(n_t, tally["naive_obs_miss"], tally["naive_obs_reviewed"],
                                tally["naive_obs_tainted_reviewed"], total)
    naive_true = _policy_summary(n_t, tally["naive_true_miss"], tally["naive_true_reviewed"],
                                 tally["naive_true_tainted_reviewed"], total)
    code, sentence = head_to_head_verdict(rule_obs, naive_obs)
    rule_relaxed = _policy_summary(n_t, tally["relaxed_miss"], tally["relaxed_reviewed"],
                                   tally["relaxed_tainted_reviewed"], total)
    rule_relaxed["max_actionable_hops"] = horizon
    zero_total = {key: sum(z[key] for z in zero.values())
                  for key in ("addresses", "truly_tainted", "with_material_value_share",
                              "truly_tainted_with_material_value_share")}
    zero_total["material_value_share"] = material_share
    summary = {
        "addresses": total, "seed": stress_seed, "truly_tainted": n_t,
        "definition": SP.describe(),
        "rule_set": {"observed": rule_obs, "error_free": rule_true,
                     "hop_limit_at_trace_horizon": rule_relaxed},
        "clause_audit": audit,
        "zero_observed_exposure": {**zero_total, "by_reason": zero},
        "funnel": funnels["observed"], "funnel_error_free": funnels["error_free"],
        "review_priorities": priorities,
        "misses_by_cause": causes,
        "injected_errors": injected,
        "naive_baseline": {"cutoff": NAIVE_EXPOSURE_CUTOFF, "observed": naive_obs,
                           "error_free": naive_true},
        "head_to_head": {
            "verdict": code, "verdict_sentence": sentence,
            "cleared_by_rule_set_kept_by_cutoff": {
                "addresses": tally["rule_clear_naive_keep"],
                "truly_tainted": tally["rule_clear_naive_keep_tainted"],
                "observed_distance_beyond_hop_limit": tally["rule_clear_naive_keep_beyond_hop_limit"]},
            "kept_by_rule_set_cleared_by_cutoff": {
                "addresses": tally["rule_keep_naive_clear"],
                "truly_tainted": tally["rule_keep_naive_clear_tainted"],
                "no_published_distance": tally["rule_keep_naive_clear_no_distance"]}},
        "strata": strata,
        "structural_gate": {"truly_tainted_auto_cleared_on_error_free_features": len(unattributable),
                            "passed": not unattributable},
    }
    return summary, unattributable, cases


def _counts(policy):
    return {"misses": policy["misses"], "human_reviewed": policy["human_reviewed"]}


def six_seed_summary(by_seed, n):
    """The stress head-to-head on TUNING_SEEDS and HELD_OUT_SEEDS, per seed and pooled."""
    rows = []
    for seed in TUNING_SEEDS + HELD_OUT_SEEDS:
        st = by_seed[seed]
        h2h = st["head_to_head"]
        rows.append({
            "seed": seed, "role": "tuning" if seed in TUNING_SEEDS else "held_out",
            "stress_seed": st["seed"], "truly_tainted": st["truly_tainted"],
            "rule_set": _counts(st["rule_set"]["observed"]),
            "naive_cutoff": _counts(st["naive_baseline"]["observed"]),
            "rule_set_hop_limit_at_trace_horizon":
                _counts(st["rule_set"]["hop_limit_at_trace_horizon"]),
            "cleared_by_rule_set_only": {
                k: h2h["cleared_by_rule_set_kept_by_cutoff"][k]
                for k in ("addresses", "truly_tainted")},
            "kept_by_rule_set_only": {
                k: h2h["kept_by_rule_set_cleared_by_cutoff"][k]
                for k in ("addresses", "truly_tainted")},
            "verdict": h2h["verdict"],
            "truly_tainted_auto_cleared_on_error_free_features":
                st["structural_gate"]["truly_tainted_auto_cleared_on_error_free_features"]})
    policies = ("rule_set", "naive_cutoff", "rule_set_hop_limit_at_trace_horizon")
    groups = {}
    for role, seeds in (("tuning", TUNING_SEEDS), ("held_out", HELD_OUT_SEEDS),
                        ("all", TUNING_SEEDS + HELD_OUT_SEEDS)):
        sel = [r for r in rows if r["seed"] in seeds]
        agg = {"seeds": list(seeds), "truly_tainted": sum(r["truly_tainted"] for r in sel)}
        for p in policies:
            agg[p] = {k: sum(r[p][k] for r in sel) for k in ("misses", "human_reviewed")}
        for key in ("cleared_by_rule_set_only", "kept_by_rule_set_only"):
            agg[key] = {k: sum(r[key][k] for r in sel) for k in ("addresses", "truly_tainted")}
        agg["seeds_with_fewer_misses_than_cutoff"] = sum(
            1 for r in sel if r["rule_set"]["misses"] < r["naive_cutoff"]["misses"])
        agg["seeds_beating_cutoff"] = sum(1 for r in sel if r["verdict"] == "beats")
        kind = {"tuning": "tuning ", "held_out": "held-out ", "all": ""}[role]
        agg["verdict"], agg["verdict_sentence"] = head_to_head_verdict(
            agg["rule_set"], agg["naive_cutoff"],
            where=f"pooled over the {len(sel)} {kind}seeds")
        agg["hop_limit_at_trace_horizon_verdict"], _ = head_to_head_verdict(
            agg["rule_set_hop_limit_at_trace_horizon"], agg["naive_cutoff"])
        groups[role] = agg
    return {"tuning_seeds": list(TUNING_SEEDS), "held_out_seeds": list(HELD_OUT_SEEDS),
            "addresses_per_seed": n, "rows": rows, "groups": groups}


# ------------------------------------------------------------------- redesign test

def _rerank_scope(case, arm):
    return arm == "all_labels" or case[1] in SP.SERIOUS


def _rerank_cell(case, arm):
    band = bisect.bisect(RERANK_SHARE_BANDS, case[4])
    if arm == "serious_labels":
        return (case[2], case[3], band)
    return ("serious" if case[1] in SP.SERIOUS else case[1], case[2], case[3], band)


def rerank_fold(fit_cases, test_cases, arm):
    """Rank cells by truly-tainted rate on the fitting cases, keep them in rank order
    within the cutoff's own review count there, then score the kept set on test cases
    that took no part in the fit. Addresses outside the arm's scope follow the cutoff."""
    cells = {}
    budget = 0
    for case in fit_cases:
        if not _rerank_scope(case, arm):
            continue
        cell = cells.setdefault(_rerank_cell(case, arm), [0, 0])
        cell[0] += 1
        cell[1] += case[0]
        budget += case[5]
    ranked = sorted(cells.items(), key=lambda kv: (
        -(kv[1][1] + RERANK_PRIOR_TAINTED) / (kv[1][0] + RERANK_PRIOR_ADDRESSES), kv[0]))
    kept, used = set(), 0
    for cell, (count, _) in ranked:
        if used + count <= budget:      # a cell that does not fit is skipped
            kept.add(cell)
            used += count
    out = {name: {key: 0 for key in RERANK_COUNTS} for name in ("cutoff", "reranked")}
    for case in test_cases:
        cutoff_keep = case[5]
        keep = (_rerank_cell(case, arm) in kept) if _rerank_scope(case, arm) else cutoff_keep
        for name, k in (("cutoff", cutoff_keep), ("reranked", keep)):
            out[name]["human_reviewed"] += k
            out[name]["misses"] += case[0] and not k
            if k:
                out[name][_label_class(case[1]) + "_label_reviews"] += 1
    out["cells_fitted"] = len(cells)
    out["cells_kept"] = len(kept)
    return out


def redesign_test(cases_by_seed):
    """Leave-one-seed-out over the tuning seeds, then fit on all tuning seeds and score
    each held-out seed. Tests what the engine's inputs contain; it is not a candidate
    engine and changes no disposition."""
    folds = [(t, "tuning_left_out", tuple(s for s in TUNING_SEEDS if s != t))
             for t in TUNING_SEEDS]
    folds += [(h, "held_out", TUNING_SEEDS) for h in HELD_OUT_SEEDS]
    arms = {}
    for arm, _ in RERANK_ARMS:
        rows = []
        for test_seed, role, fit_seeds in folds:
            fit = [case for s in fit_seeds for case in cases_by_seed[s]]
            res = rerank_fold(fit, cases_by_seed[test_seed], arm)
            code, _ = head_to_head_verdict(res["reranked"], res["cutoff"])
            rows.append({"test_seed": test_seed, "role": role, "fit_seeds": list(fit_seeds),
                         **res, "verdict": code})
        pooled = {}
        for role in ("tuning_left_out", "held_out"):
            sel = [r for r in rows if r["role"] == role]
            agg = {p: {k: sum(r[p][k] for r in sel) for k in RERANK_COUNTS}
                   for p in ("cutoff", "reranked")}
            agg["verdict"], _ = head_to_head_verdict(agg["reranked"], agg["cutoff"])
            agg["seeds"] = len(sel)
            agg["seeds_where_reranking_beats_cutoff"] = sum(
                1 for r in sel if r["verdict"] == "beats")
            pooled[role] = agg
        arms[arm] = {"folds": rows, "pooled": pooled}
    return {"share_bands": list(RERANK_SHARE_BANDS),
            "prior": {"tainted": RERANK_PRIOR_TAINTED, "addresses": RERANK_PRIOR_ADDRESSES},
            "arms": arms}


def _git_sha():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"],
                                       cwd=HERE, stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


def _share(count, total):
    return f"{count / total:.1%}" if total else "0.0%"


def stress_bound_sentence(n_tainted, misses):
    """The bound for a population where misses are expected. `attest.bound_sentence`
    is worded for the zero-miss case, so the same exact bound is stated here in words
    that fit a non-zero count."""
    b = attest.false_negative_bound(n_tainted, misses)
    return (
        f"**Statistical bound.** {misses:,} misses were observed among {n_tainted:,} truly "
        f"tainted addresses (observed miss rate {b['observed_fn_rate']:.2%}). The exact "
        f"one-sided 95% Clopper-Pearson upper bound on the miss rate is "
        f"**{b['fn_rate_upper_bound']:.4%}** (recall at least "
        f"**{b['recall_lower_bound']:.4%}**) *on this synthetic population, under the assumed "
        f"error rates*. The bound reflects sample size only. It says nothing about whether "
        f"the assumed error rates resemble a real attribution feed."
    )


def _error_rate_text(definition):
    rates = definition["assumed_error_rates"]
    lo, hi = definition["ordinary_share_noise"]
    plo, phi = definition["partial_trace_factor"]
    return {
        "unlabelled_intermediary": f"{rates['unlabelled_intermediary_given_relays']:.0%} of "
                                   "paths that have relay wallets",
        "category_mislabel": f"{rates['category_mislabel']:.0%} of addresses",
        "commingling_flag_missing": f"{rates['commingling_flag_missing_given_service']:.0%} "
                                    "of paths with a real commingling service",
        "commingling_flag_spurious": f"{rates['commingling_flag_spurious_given_eligible']:.0%} "
                                     "of paths of 2+ transfers with no real service",
        "value_share_noise": f"every address not partially traced; share multiplied by "
                             f"{lo}-{hi}",
        "value_share_partial_trace": f"{rates['partial_trace']:.0%} of addresses; share "
                                     f"multiplied by {plo}-{phi}",
        "distance_unpublished": f"{rates['distance_unpublished']:.0%} of addresses",
    }


ERROR_MEANING = {
    "unlabelled_intermediary": "relay wallets the source entity controls are not attributed "
                               "to it, so the observed distance is too long",
    "category_mislabel": "the source cluster carries the wrong category label, or none",
    "commingling_flag_missing": "a real commingling service on the path is not flagged",
    "commingling_flag_spurious": "an ordinary intermediary is flagged as a commingling service",
    "value_share_noise": "ordinary estimation noise on the traced value share",
    "value_share_partial_trace": "only part of the value that moved is traced",
    "distance_unpublished": "the feed carries no numeric hop distance",
    CAUSE_SEVERAL: "two or more injected errors, each enough on its own to clear the address",
    CAUSE_COMBINATION: "no single injected error clears the address; together they do",
}


def render_stress_section(stress, config, A):
    d = stress["definition"]
    obs = stress["rule_set"]["observed"]
    free = stress["rule_set"]["error_free"]
    naive = stress["naive_baseline"]
    funnel = stress["funnel"]
    total = stress["addresses"]
    n_t = stress["truly_tainted"]
    h2h = stress["head_to_head"]
    gate = stress["structural_gate"]
    rate_text = _error_rate_text(d)

    A("## 7. Stress population — latent truth, error-prone attribution")
    A("Sections 2 to 6 report a population whose groups were built to match the engine's "
      "own clear causes. This section reports a second population built independently of "
      "them by `stress_population.py`, which does not import the engine and holds none of "
      f"its thresholds. {total:,} addresses, stress seed `{stress['seed']}` (run seed + "
      f"{STRESS_SEED_OFFSET:,}).")
    A("")
    A("**Latent truth.** What actually happened to each address is simulated first: one "
      f"source entity with a true category, 0-{d['max_relay_wallets']} relay wallets the "
      "entity itself controls, "
      f"1-{d['trace_horizon']} transfers each carrying a share of the receiving wallet's "
      f"inflow, and a commingling service on {d['commingling_service_prob']:.0%} of paths "
      "with 2+ transfers. Ground truth is read from that record and nothing else. An "
      "address is **truly tainted** when a serious illicit source supplies at least "
      f"**{d['material_share']:.0%}** of its inflow, at most **{d['proximate_hops']}** "
      "transfers away, with no commingling service on the path. That materiality "
      "definition is a stated choice in `stress_population.py`, not a regulatory constant.")
    A("")
    A("**Observed features.** The engine never sees the latent record. It sees what an "
      "attribution layer would report, pushed through the same `_lib/graph` propagation as "
      "the constructed population, with the errors below injected independently of the "
      "truth class. A feed that publishes no hop distance cannot have distance decay "
      "applied to it, so those addresses carry severity x value share with a null "
      "distance. The rates are assumptions chosen to exercise each failure mode. They "
      "are not measured vendor error rates.")
    A("")
    A("| Injected observation error | What goes wrong | Assumed rate | Addresses | Truly tainted |")
    A("| --- | --- | --- | --- | --- |")
    for name in SP.ERROR_TYPES:
        e = stress["injected_errors"][name]
        A(f"| `{name}` | {ERROR_MEANING[name]} | {rate_text[name]} | {e['addresses']:,} | "
          f"{e['truly_tainted']:,} |")
    A("")
    A("### 7.1 Result on observed features")
    A(f"- Truly tainted addresses: **{n_t:,}** of {total:,} ({_share(n_t, total)})")
    A(f"- Missed (auto-cleared on observed features): **{obs['misses']:,}** — recall "
      f"**{obs['recall']:.4f}**")
    A(f"- To a human: {obs['human_reviewed']:,} ({_share(obs['human_reviewed'], total)}); "
      f"{obs['tainted_per_100_reviewed']:.1f} truly tainted per 100 reviewed")
    A("")
    A(stress_bound_sentence(n_t, obs["misses"]))
    A("")
    A("| Disposition | Count | Share |")
    A("| --- | --- | --- |")
    for k in ("AUTO_CLEAR", "ANALYST_REVIEW", "ESCALATE"):
        A(f"| {k} | {funnel[k]:,} | {_share(funnel[k], total)} |")
    pr = stress["review_priorities"]
    A(f"\nAnalyst-review priority — HIGH {pr['HIGH']:,} · MEDIUM {pr['MEDIUM']:,} · "
      f"LOW {pr['LOW']:,}.")
    A("")
    A("### 7.2 Misses by injected cause")
    A("Each miss is re-scored with one of its injected errors applied at a time to the "
      "error-free view. An error that clears the address on its own is a sufficient cause.")
    A("")
    A("| Cause | Meaning | Misses | Share of misses |")
    A("| --- | --- | --- | --- |")
    causes = stress["misses_by_cause"]
    for name in SP.ERROR_TYPES + (CAUSE_SEVERAL, CAUSE_COMBINATION):
        A(f"| `{name}` | {ERROR_MEANING[name]} | {causes[name]:,} | "
          f"{_share(causes[name], obs['misses'])} |")
    attributed = sum(causes.values())
    A(f"| **Total attributed** | | **{attributed:,}** | "
      f"{_share(attributed, obs['misses'])} |")
    A("")
    A("### 7.3 Structural gate")
    cleared_free = gate["truly_tainted_auto_cleared_on_error_free_features"]
    A(f"Scored on error-free features, the engine auto-cleared **{cleared_free}** of the "
      f"{n_t:,} truly tainted addresses. Every miss in 7.1 is therefore attributable to an "
      "injected observation error, and 7.2 accounts for each of them. `run_validation.py` "
      "exits non-zero if that count is ever above zero.")
    A("")
    A("The gate is deliberately not zero misses on observed features. An engine handed a "
      "wrong category label or a spurious commingling flag cannot recover the truth, and "
      "the miss count in 7.1 is the measure of that exposure. The gate asserts something "
      "narrower and checkable: with correct inputs, no clear cause reaches a truly tainted "
      "address at the stated materiality definition.")
    A("")
    A("### 7.4 Head-to-head against a bare exposure cutoff")
    A(f"Naive baseline: send the address to review when exposure is at or above "
      f"{naive['cutoff']}, clear it otherwise. Same addresses, same features, no named "
      "causes.")
    A("")
    A("| Policy | Features | Misses | Recall | Miss rate ≤ (95%) | To a human | Share | Truly tainted per 100 reviewed |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for label, feats, m in (("Rule set", "observed", obs),
                            ("Naive cutoff", "observed", naive["observed"]),
                            ("Rule set", "error-free", free),
                            ("Naive cutoff", "error-free", naive["error_free"])):
        A(f"| {label} | {feats} | {m['misses']:,} | {m['recall']:.4f} | "
          f"{m['fn_rate_upper_bound_95']:.2%} | {m['human_reviewed']:,} | "
          f"{m['review_share']:.1%} | {m['tainted_per_100_reviewed']:.1f} |")
    A("")
    A(h2h["verdict_sentence"])
    A("")
    a = h2h["cleared_by_rule_set_kept_by_cutoff"]
    b = h2h["kept_by_rule_set_cleared_by_cutoff"]
    A("Where the two policies disagree on observed features:")
    A("")
    A(f"- Cleared by the rule set, kept by the cutoff: {a['addresses']:,} addresses, "
      f"{a['truly_tainted']:,} of them truly tainted. In "
      f"{a['observed_distance_beyond_hop_limit']:,} of the {a['addresses']:,} the observed "
      f"distance is beyond the {config.max_actionable_hops}-hop limit while observed "
      "exposure is still at or above the cutoff.")
    A(f"- Kept by the rule set, cleared by the cutoff: {b['addresses']:,} addresses, "
      f"{b['truly_tainted']:,} of them truly tainted. {b['no_published_distance']:,} of the "
      f"{b['addresses']:,} have no published hop distance.")
    A("")
    A("Read the error-free rows as what each policy does with correct inputs, and the "
      "observed rows as what the assumed attribution errors cost. This comparison counts "
      "clear-or-keep decisions only. It does not credit the named reason attached to each "
      "clear or the ESCALATE / ANALYST_REVIEW split, which the cutoff does not produce.")
    A("")
    A("### 7.5 What the materiality definition leaves out")
    A("Every latent stratum, the positive class first, with what the engine did to each "
      "on observed features. The last column is the count auto-cleared on error-free "
      "features: clears the engine makes with correct inputs, by design of its clear "
      "causes. For the strata below the first row, those clears are latent taint the "
      "definition leaves outside the gate.")
    A("")
    A("| Latent stratum | Definition | Addresses | Auto-cleared | Review | Escalate | Auto-cleared on error-free features |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for name in SP.STRATA:
        st = stress["strata"][name]
        A(f"| `{name}` | {SP.STRATUM_MEANING[name]} | {st['total']:,} | {st['AUTO_CLEAR']:,} | "
          f"{st['ANALYST_REVIEW']:,} | {st['ESCALATE']:,} | {st['auto_cleared_error_free']:,} |")
    A("")
    render_six_seed_section(stress, A)
    render_clause_audit_section(stress, config, A)
    render_redesign_section(stress, A)


def _pair(policy):
    return f"{policy['misses']:,} / {policy['human_reviewed']:,}"


def _only(entry):
    return f"{entry['addresses']:,} ({entry['truly_tainted']:,})"


def _seed_span(seeds):
    return f"{seeds[0]} to {seeds[-1]}"


def render_six_seed_section(stress, A):
    six = stress["six_seed"]
    groups = six["groups"]
    horizon = stress["rule_set"]["hop_limit_at_trace_horizon"]["max_actionable_hops"]
    tune, held = _seed_span(six["tuning_seeds"]), _seed_span(six["held_out_seeds"])
    A("### 7.6 Six seeds — three used for the redesign attempt, three held out")
    A(f"Sections 7.1 to 7.5 report one seed. This is the same comparison on six fixed run "
      f"seeds, {six['addresses_per_seed']:,} stress addresses each. Seeds {tune} are the "
      f"only seeds the redesign attempt in 7.8 was designed on. Seeds {held} were held out "
      "of that work and scored after the harness was fixed. No engine constant changed as "
      "a result of the attempt, so there is no tuned value for the held-out seeds to "
      "protect. They are reported so a reader can check that neither this comparison nor "
      "the redesign test depends on which seeds were looked at.")
    A("")
    A("Each policy cell is misses / addresses to a human. The two `only` columns count the "
      "addresses where the policies disagree, with the truly tainted among them in "
      "brackets.")
    A("")
    A(f"| Run seed | Role | Truly tainted | Rule set | Naive cutoff | Cleared by rule set "
      f"only | Kept by rule set only | Rule set, hop limit at {horizon} | Clears on "
      "error-free features |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in six["rows"]:
        A(f"| {r['seed']} | {ROLE_LABEL[r['role']]} | {r['truly_tainted']:,} | "
          f"{_pair(r['rule_set'])} | {_pair(r['naive_cutoff'])} | "
          f"{_only(r['cleared_by_rule_set_only'])} | {_only(r['kept_by_rule_set_only'])} | "
          f"{_pair(r['rule_set_hop_limit_at_trace_horizon'])} | "
          f"{r['truly_tainted_auto_cleared_on_error_free_features']} |")
    for role, label in (("tuning", f"**Seeds {tune}**"), ("held_out", f"**Seeds {held}**")):
        g = groups[role]
        A(f"| {label} | pooled | {g['truly_tainted']:,} | {_pair(g['rule_set'])} | "
          f"{_pair(g['naive_cutoff'])} | {_only(g['cleared_by_rule_set_only'])} | "
          f"{_only(g['kept_by_rule_set_only'])} | "
          f"{_pair(g['rule_set_hop_limit_at_trace_horizon'])} | |")
    A("")
    t, h, every = groups["tuning"], groups["held_out"], groups["all"]
    A(f"The rule set had fewer misses than the cutoff on "
      f"**{t['seeds_with_fewer_misses_than_cutoff']} of {len(t['seeds'])}** tuning seeds and "
      f"**{h['seeds_with_fewer_misses_than_cutoff']} of {len(h['seeds'])}** held-out seeds.")
    A("")
    A(f"- Tuning seeds. {t['verdict_sentence']}")
    A(f"- Held-out seeds. {h['verdict_sentence']}")
    A("")
    relaxed_all = every["rule_set_hop_limit_at_trace_horizon"]
    only = every["cleared_by_rule_set_only"]
    queue_rate = (100 * (every["truly_tainted"] - every["rule_set"]["misses"])
                  / every["rule_set"]["human_reviewed"])
    only_rate = 100 * only["truly_tainted"] / only["addresses"] if only["addresses"] else 0.0
    A(f"**What the hop limit costs.** The last policy column re-scores the rule set with "
      f"`max_actionable_hops` moved from its default to the trace horizon ({horizon}), so "
      "rule 5 can no longer clear on distance alone. It is a sensitivity, not the engine. "
      f"Pooled over the six seeds it has {relaxed_all['misses']:,} misses against the "
      f"cutoff's {every['naive_cutoff']['misses']:,} and the rule set's "
      f"{every['rule_set']['misses']:,}, and sends {relaxed_all['human_reviewed']:,} "
      f"addresses to a human against {every['naive_cutoff']['human_reviewed']:,} and "
      f"{every['rule_set']['human_reviewed']:,}. The default hop limit clears "
      f"{only['addresses']:,} addresses the cutoff keeps, {only['truly_tainted']:,} of them "
      f"truly tainted. That is {only_rate:.1f} truly tainted per 100 cleared; the queue the "
      f"rule set does send to a human holds {queue_rate:.1f} per 100.")
    A("")


CLEAR_TRIGGERS = sum(1 for _, decision, _ in AUDIT_CAUSES if decision == "clear")


def redundant_clear_triggers(audit):
    """Clearing triggers that never cleared an address the naive cutoff keeps."""
    return [name for name, decision, _ in AUDIT_CAUSES
            if decision == "clear" and audit[name]["cutoff_decides_otherwise"] == 0]


def render_clause_audit_section(stress, config, A):
    audit = stress["clause_audit"]
    zero = stress["zero_observed_exposure"]
    rule_misses = stress["rule_set"]["observed"]["misses"]
    naive = stress["naive_baseline"]
    naive_misses = naive["observed"]["misses"]
    A("### 7.7 Why the named causes do not separate from the cutoff")
    A("Observed features, run seed. Every disposition carries a cause code "
      "(`scorer.CAUSES`); rule 5 is split here into its two triggers. `Cutoff decides "
      "otherwise` counts the addresses where the naive cutoff makes the opposite "
      "clear-or-keep decision.")
    A("")
    A("| Cause | Decision | Fires when | Addresses | Truly tainted | Cutoff decides otherwise | Truly tainted among those |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for name, decision, meaning in AUDIT_CAUSES:
        e = audit[name]
        A(f"| `{name}` | {decision} | {meaning} | {e['addresses']:,} | "
          f"{e['truly_tainted']:,} | {e['cutoff_decides_otherwise']:,} | "
          f"{e['truly_tainted_among_those']:,} |")
    A("")
    redundant = redundant_clear_triggers(audit)
    differing = [name for name, _, _ in AUDIT_CAUSES if audit[name]["cutoff_decides_otherwise"]]
    cleared = sum(audit[name]["addresses"] for name in redundant)
    A(f"**Redundant with the cutoff.** {len(redundant)} of the "
      f"{CLEAR_TRIGGERS} clearing triggers "
      f"({', '.join('`%s`' % n for n in redundant)}) clear {cleared:,} addresses and the "
      "cutoff clears every one of them too." +
      (" That is arithmetic, not chance. Exposure is severity x value share x "
       "decay^distance, so it can never exceed the value share. A severity of 0 or a "
       "commingling flag makes exposure 0, and a value share under "
       f"{config.deminimis_fraction} puts exposure under {config.deminimis_fraction}, all "
       f"below the {naive['cutoff']} cutoff. The dilution floor is the cutoff itself."
       if {"benign_category", "broken_intermediary", "de_minimis",
           "exposure_under_floor"} <= set(redundant)
       and config.deminimis_fraction <= naive["cutoff"] == config.dilution_floor else ""))
    A("")
    A(f"**Where the rule set can differ.** " +
      (f"Only {' and '.join('`%s`' % n for n in differing)}. " if differing else
       "Nowhere on this seed. ") +
      "The hop limit clears addresses the cutoff keeps, and the hold on an unpublished "
      "distance keeps addresses the cutoff clears. The table gives how many of each are "
      "truly tainted.")
    A("")
    by = zero["by_reason"]
    queue = stress["rule_set"]["observed"]
    wide = zero["with_material_value_share"]
    wide_t = zero["truly_tainted_with_material_value_share"]
    A(f"**Misses behind a zero exposure.** {zero['truly_tainted']:,} of the rule set's "
      f"{rule_misses:,} misses, and the same {zero['truly_tainted']:,} of the cutoff's "
      f"{naive_misses:,}, arrive with an observed exposure of exactly 0: "
      f"{by['benign_or_absent_label']['truly_tainted']:,} behind a benign or absent label "
      f"and {by['commingling_flag']['truly_tainted']:,} behind a commingling flag. Category, "
      "exposure and the flag cannot tell them from the other "
      f"{zero['addresses'] - zero['truly_tainted']:,} zero-exposure addresses, where zero is "
      "correct. Only the value share narrows the search: "
      f"{wide:,} zero-exposure addresses carry an observed value share of at least "
      f"{zero['material_value_share']:.0%}, and {wide_t:,} of those are truly tainted. That "
      f"is {100 * wide_t / wide if wide else 0.0:.1f} truly tainted per 100 reviewed, against "
      f"{queue['tainted_per_100_reviewed']:.1f} per 100 in the rule set's current queue of "
      f"{queue['human_reviewed']:,}. No setting of the engine's constants reaches these "
      f"addresses, and a rule that sent them all to a human would take the queue from "
      f"{queue['human_reviewed']:,} to {queue['human_reviewed'] + wide:,}.")
    A("")
    A(f"**What is left.** {rule_misses - zero['truly_tainted']:,} rule-set misses and "
      f"{naive_misses - zero['truly_tainted']:,} cutoff misses have a positive observed "
      "exposure. Their inputs carry an understated value share, an inflated distance, or a "
      "serious source relabelled as a lower-severity one. Each of those errors moves "
      "exposure, the one number the cutoff already ranks on. Section 7.8 tests whether "
      "using distance and value share separately recovers any of them.")
    A("")


def render_redesign_section(stress, A):
    test = stress["redesign_test"]
    six = stress["six_seed"]
    tune, held = _seed_span(six["tuning_seeds"]), _seed_span(six["held_out_seeds"])
    edges = ", ".join(f"{e:g}" for e in test["share_bands"])
    A("### 7.8 Redesign test — can the same inputs be re-ranked to beat the cutoff?")
    A("A redesign of the rules was attempted before the engine's claim was restated. This "
      "test is the evidence for the outcome. It asks whether the commingling flag, the "
      "observed distance and the value share, used separately instead of through the "
      "exposure product, hold information the cutoff wastes.")
    A("")
    A(f"**Method.** Each address falls in a cell: commingling flag, observed distance, and "
      f"value-share band (edges {edges}). Cells are ranked by the truly tainted rate seen on "
      f"the fitting seeds, computed as (truly tainted + {test['prior']['tainted']}) / "
      f"(addresses + {test['prior']['addresses']}) so a near-empty cell cannot rank first by "
      "chance. Cells are kept in rank order while the kept count stays within the cutoff's "
      "own review count on the fitting seeds; a cell that does not fit is skipped. The kept "
      "cells are then applied to a seed that took no part in the fit. The ranking uses "
      "ground-truth labels from the generator, so it is a test of what the inputs contain. "
      "It is not a candidate engine and nothing in it is a named cause.")
    A("")
    A("| Arm | Test seed | Role | Fit on seeds | Cutoff: misses / to a human | Re-ranked: misses / to a human | Outcome |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for arm, label in RERANK_ARMS:
        result = test["arms"][arm]
        for r in result["folds"]:
            A(f"| {label} | {r['test_seed']} | {ROLE_LABEL[r['role']]} | "
              f"{', '.join(str(x) for x in r['fit_seeds'])} | {_pair(r['cutoff'])} | "
              f"{_pair(r['reranked'])} | `{r['verdict']}` |")
        for role, span in (("tuning_left_out", tune), ("held_out", held)):
            g = result["pooled"][role]
            A(f"| {label} | **{span}** | pooled | | {_pair(g['cutoff'])} | "
              f"{_pair(g['reranked'])} | `{g['verdict']}` |")
    A("")
    A("`beats`: fewer misses with no more review volume. `trade`: fewer misses bought with "
      "more reviews. `matches_misses_fewer_reviews`: the same misses at lower review "
      "volume. `indistinguishable`: the same misses and the same volume. `does_not_beat`: "
      "more misses, or the same misses at higher volume. A miss outweighs review cost in "
      "this framework, so more misses is a loss whatever the volume does.")
    A("")
    serious = test["arms"]["serious_labels"]["pooled"]
    sh, st = serious["held_out"], serious["tuning_left_out"]
    A(f"**Serious labels only.** The re-ranking beat the cutoff on "
      f"{st['seeds_where_reranking_beats_cutoff']} of {st['seeds']} left-out tuning seeds and "
      f"{sh['seeds_where_reranking_beats_cutoff']} of {sh['seeds']} held-out seeds. Pooled "
      f"over the held-out seeds it has {sh['reranked']['misses']:,} misses against the "
      f"cutoff's {sh['cutoff']['misses']:,}, at {sh['reranked']['human_reviewed']:,} against "
      f"{sh['cutoff']['human_reviewed']:,} addresses to a human. " +
      ("That is a measured gain. A rule over distance and value share could earn a place "
       "on this evidence, and none has been written from it here."
       if sh["verdict"] == "beats" else
       "It has fewer misses only by sending more addresses to a human, which is not a gain "
       "at equal review volume."
       if sh["verdict"] == "trade" else
       "Using distance and value share separately found nothing the exposure product "
       "misses. The product already trades them off close to the way the truly tainted "
       "rate does."))
    A("")
    every = test["arms"]["all_labels"]["pooled"]
    eh, et = every["held_out"], every["tuning_left_out"]
    A(f"**Every label.** The re-ranking beat the cutoff on "
      f"{et['seeds_where_reranking_beats_cutoff']} of {et['seeds']} left-out tuning seeds and "
      f"{eh['seeds_where_reranking_beats_cutoff']} of {eh['seeds']} held-out seeds. Pooled "
      f"over the held-out seeds it has {eh['reranked']['misses']:,} misses against "
      f"{eh['cutoff']['misses']:,}, at {eh['reranked']['human_reviewed']:,} against "
      f"{eh['cutoff']['human_reviewed']:,} addresses to a human. By observed label it "
      f"sends {eh['reranked']['grey_label_reviews']:,} grey-labelled addresses to a human "
      f"where the cutoff sends {eh['cutoff']['grey_label_reviews']:,}, "
      f"{eh['reranked']['serious_label_reviews']:,} serious-labelled against "
      f"{eh['cutoff']['serious_label_reviews']:,}, and "
      f"{eh['reranked']['benign_or_absent_label_reviews']:,} benign- or un-labelled against "
      f"{eh['cutoff']['benign_or_absent_label_reviews']:,}. " +
      ("The gain comes from the definition of the positive class, not from the inputs. "
       "`Truly tainted` excludes grey sources by definition, so every grey-labelled review "
       "the ranking drops costs nothing on this population, and the saving is spent on "
       "addresses the cutoff clears. A rule built on that would be fitted to the generator's "
       "definition of truth. Whether exposure to a high-risk exchange or a gambling service "
       "deserves a human is a policy question this population cannot answer, so no such "
       "rule is adopted."
       if eh["verdict"] in ("beats", "trade") else
       "Even with the freedom to drop grey-labelled reviews, which the definition of the "
       "positive class makes free on this population, the ranking did not beat the cutoff."))
    A("")
    A("**Outcome.** No rule was changed. Most misses sit behind a zero exposure, where "
      "only a broad review of benign-labelled and commingled addresses could reach them "
      "(7.7), and the remaining misses sit on the scale the cutoff already ranks. The named causes are kept for what they do "
      "provide: a stated reason and a cause code on every disposition, the ESCALATE / "
      "ANALYST_REVIEW split, and a hold on unpublished distance. They are not offered as "
      "an accuracy gain over the cutoff, and the hop limit costs misses (7.6).")
    A("")


def render_report(op, sweep, manifest, baseline, stress, config):
    c = op["confusion"]; v = op["volume"]; f = op["funnel"]; cats = op["per_category_clear_rate"]
    cat_rows = [{"fp_category": k, "count": cats[k]["total"], "auto_cleared": cats[k]["auto_cleared"],
                 "clear_rate": cats[k]["clear_rate"]} for k in FP_CATEGORIES if k in cats]
    cat_tbl = metrics.markdown_table(cat_rows, ["fp_category", "count", "auto_cleared", "clear_rate"])
    sweep_tbl = metrics.markdown_table(sweep, ["threshold", "fp_cleared", "fp_clear_rate", "fn_leaked", "recall"])
    s_obs = stress["rule_set"]["observed"]
    d = stress["definition"]
    strata = stress["strata"]
    L = []; A = L.append
    A("# Validation Report — On-Chain KYT Address-Risk Framework")
    A("")
    A("> ILLUSTRATIVE / SYNTHETIC. Figures are produced by running the reference "
      "scorer over two seeded, fully synthetic populations whose exposure features are "
      "derived by the real `_lib/graph` taint propagation. No real address is "
      "represented. Numbers are emitted by `run_validation.py`, not authored.")
    A("")
    A(f"**Run:** seed `{manifest['seed']}` · {manifest['addresses']:,} addresses · "
      f"git `{manifest['git_sha']}` · {manifest['generated_utc']}")
    A("")
    A(f"**Headline:** recall on high-risk addresses **{c['recall']:.4f}** "
      f"(false negatives: **{op['fn_count']}**), false-positive reduction "
      f"**{c['specificity']:.1%}**, human review volume cut by "
      f"**{v['human_workload_reduction']:.1%}** "
      f"({v['total_addresses']:,} addresses → {v['human_reviewed']:,} to a human).")
    A("")
    A("**Read the headline with its scope.** It describes the constructed population, "
      "whose groups were built to match the engine's own clear causes. It shows the rules "
      "are implemented as written. It does not show they hold on cases that were not "
      "designed around them (section 9).")
    A("")
    A(f"**Stress population (section 7):** {stress['addresses']:,} addresses with ground "
      "truth from a latent flow model and features from an error-prone attribution layer. "
      f"The engine missed **{s_obs['misses']:,}** of **{stress['truly_tainted']:,}** truly "
      f"tainted addresses — recall **{s_obs['recall']:.4f}**, exact one-sided 95% upper "
      f"bound on the miss rate **{s_obs['fn_rate_upper_bound_95']:.2%}** — and sent "
      f"{s_obs['human_reviewed']:,} to a human. Every miss traces to an injected "
      f"observation error. {stress['head_to_head']['verdict_sentence']}")
    A("")
    six_all = stress["six_seed"]["groups"]["all"]
    six_held = stress["six_seed"]["groups"]["held_out"]
    A(f"**Six seeds (section 7.6):** the rule set had fewer misses than the cutoff on "
      f"**{six_all['seeds_with_fewer_misses_than_cutoff']} of {len(six_all['seeds'])}** "
      f"seeds, including {six_held['seeds_with_fewer_misses_than_cutoff']} of the "
      f"{len(six_held['seeds'])} held out of the redesign attempt. A redesign was attempted "
      "and no rule was changed (section 7.8). The named causes give a reason and a cause "
      "code for every disposition. This report does not claim they improve recall or "
      "review volume over a bare exposure cutoff.")
    A("")
    A("## 1. Methodology summary")
    A("Each flagged address is dispositioned AUTO_CLEAR / ANALYST_REVIEW / ESCALATE "
      "from its strongest tainted-path exposure to an illicit entity (severity, hop "
      "distance with decay, traceable value share, and whether a commingling "
      "intermediary breaks the trail). Auto-clears only on a named cause; never "
      "auto-clears material, proximate, unbroken exposure to a serious category. "
      "Full spec: `METHODOLOGY.md`.")
    A("")
    A("The engine is validated on two populations with different jobs. The constructed "
      "population (sections 2 to 6 and 8) is an implementation test gated at zero misses. "
      "The stress population (section 7) is built independently of the rules, reports "
      "misses caused by wrong inputs, and is gated on those misses being attributable to "
      "the wrong inputs rather than to the rules.")
    A("")
    A("## 2. Synthetic-population construction")
    A(f"**Constructed population.** {manifest['addresses']:,} addresses; ~6% genuinely "
      "high-risk. Each address's "
      "exposure features are computed by `_lib/graph` over a constructed subgraph "
      "(seed, optional commingling breaker, intermediates). False positives span "
      "benign-category, broken-intermediary, de-minimis, diluted-distant, and a "
      "mid-severity ambiguous residual that is left open by design. Each group is "
      "generated to land on one disposition outcome, so ground truth here is the group "
      "label.")
    A("")
    A(f"**Stress population.** {stress['addresses']:,} addresses whose ground truth comes "
      "from a latent flow model and whose features carry injected attribution error. "
      "Construction, definition of truly tainted, and results are in section 7.")
    A("")
    A("## 3. Operating-point results")
    A("Constructed population.")
    A("")
    A(f"- **Recall (high-risk retained): {c['recall']:.4f}** — "
      f"**false negatives: {op['fn_count']}**")
    A(f"- False-positive reduction (specificity): {c['specificity']:.4f}")
    A(f"- Precision of the retained queue: {c['precision']:.4f}")
    A(f"- Confusion — TP {c['tp']:,} · FP {c['fp']:,} · TN {c['tn']:,} · FN {c['fn']:,}")
    A("")
    A("| Disposition | Count | Share |")
    A("| --- | --- | --- |")
    for k in ("AUTO_CLEAR", "ANALYST_REVIEW", "ESCALATE"):
        A(f"| {k} | {f[k]:,} | {f[k]/v['total_addresses']:.1%} |")
    A(f"\nAnalyst-review priority — HIGH {op['review_priorities']['HIGH']:,} · "
      f"MEDIUM {op['review_priorities']['MEDIUM']:,} · LOW {op['review_priorities']['LOW']:,}.")
    A("")
    A("## 4. Per-category false-positive clear rate")
    A("Constructed population. The `ambiguous_residual` band (mid-severity, moderate "
      "exposure) is deliberately "
      "NOT auto-cleared — it goes to a human. The other categories clear on a named, "
      "provable cause. Each of those categories was generated to satisfy the cause that "
      "clears it, so a 1.0 clear rate confirms the implementation and nothing more.")
    A("")
    A(cat_tbl)
    A("")
    A("## 5. Threshold-sensitivity analysis")
    A("Constructed population. A naive policy auto-clearing on the risk score `<= T`, "
      "for comparison with the deployed policy, which clears only on a named cause.")
    A("")
    A(sweep_tbl)
    A("")
    same = baseline["same_decision_as_rule_set"]
    A(f"A bare cutoff that clears every address with exposure under {baseline['cutoff']} "
      f"clears {baseline['fp_cleared']:,} false positives ({baseline['fp_clear_rate']:.2%}) "
      f"and leaks {baseline['fn_leaked']:,} high-risk addresses on this population. The "
      f"rule set clears {c['tn']:,} and leaks {c['fn']:,}. The two make the same "
      f"clear-or-keep decision on {same:,} of {baseline['addresses']:,} addresses.")
    A("")
    if same == baseline["addresses"]:
        A("**This population cannot tell the rule set apart from that cutoff.** The table "
          "shows a threshold leaking only once it rises past the cutoff; below that point "
          "the named causes add no measurable recall or volume benefit here. Section 7.4 "
          "repeats the comparison on a population that was not built around the rules.")
    else:
        A("The rule set and the cutoff differ on this population; section 7.4 repeats the "
          "comparison on a population that was not built around the rules.")
    A("")
    A("## 6. False-negative safety argument")
    A("Constructed population. The stress population has its own bound and its own gate "
      "in section 7.")
    A("")
    A(attest.bound_sentence(c["tp"], c["fn"], unit="truly tainted addresses"))
    A("")
    A(f"1. Of {manifest['true_risk']:,} genuinely high-risk addresses, "
      f"**{op['fn_count']} were auto-cleared** — recall {c['recall']:.4f}.")
    A("2. Safety is structural: material, proximate, unbroken exposure to a serious "
      "category cannot satisfy any clear cause — it is not benign, not broken by an "
      "intermediary, not de-minimis, and not diluted/distant.")
    A("3. Enforced as a build gate — `run_validation.py` exits non-zero if any "
      "high-risk address is auto-cleared.")
    A("4. The high-risk addresses here were generated inside the region no clear cause "
      "reaches, so this result confirms the rules behave as specified. Section 7 tests "
      "the same claim against a ground truth that does not come from the rules.")
    A("")
    render_stress_section(stress, config, A)
    A("## 8. Volume / funnel impact")
    A(f"Constructed population: {v['total_addresses']:,} addresses → {v['auto_cleared']:,} "
      f"auto-cleared "
      f"({v['auto_cleared']/v['total_addresses']:.1%}) → {v['human_reviewed']:,} to a "
      f"human ({v['human_reviewed']/v['total_addresses']:.1%}), recall held at 1.0.")
    A("")
    sf = stress["funnel"]
    A(f"Stress population: {stress['addresses']:,} addresses → {sf['AUTO_CLEAR']:,} "
      f"auto-cleared ({_share(sf['AUTO_CLEAR'], stress['addresses'])}) → "
      f"{s_obs['human_reviewed']:,} to a human "
      f"({_share(s_obs['human_reviewed'], stress['addresses'])}), recall "
      f"{s_obs['recall']:.4f}. The two funnels are not comparable: the populations have "
      "different compositions by design.")
    A("")
    A("## 9. Limitations")
    A("- **The constructed population is circular.** Its false-positive groups are "
      "generated to satisfy the engine's own clear causes (benign category, a path "
      f"through a commingling service, a value share under {config.deminimis_fraction:.0%}, "
      f"more than {config.max_actionable_hops} hops, exposure under "
      f"{config.dilution_floor}), and its high-risk groups are generated inside the region "
      f"no clear cause reaches. Zero misses in {c['tp']:,} there shows the rules are "
      "implemented as written and catches a regression in them. It does not show the "
      "rules hold on cases that were not designed around them. " +
      ("Section 5 shows it cannot distinguish the rule set from a single exposure cutoff."
       if same == baseline["addresses"] else
       f"Section 5 shows a single exposure cutoff reproduces the rule set's clear-or-keep "
       f"decision on {same:,} of {baseline['addresses']:,} of its addresses."))
    A("- **Why the stress population was added, and what it shows.** It takes ground "
      "truth from a latent flow model and hands the engine features with attribution "
      "error, so the engine meets cases that were not built to match its rules. It shows "
      "two things: with correct inputs the engine auto-clears no truly tainted address at "
      "the stated materiality definition (the gate in 7.3), and with wrong inputs at the "
      "assumed rates it loses the number of addresses in 7.1, to the causes in 7.2.")
    A("- **What the stress population does not show.** Its error rates are assumptions, "
      "not measurements of any attribution vendor, so stress recall is conditional on "
      "them and is not an estimate of live recall. Its latent model gives each address "
      "one funding path from one source; an address funded by several illicit sources, "
      "each below the materiality line, is not modelled, and the engine's input contract "
      "(one strongest exposure) could not represent it. Both populations are synthetic "
      "chains, not a real chain graph.")
    mp = strata["moderate_proximate"]; md = strata["material_distant"]
    A("- **The materiality definition is a choice, and the engine clears below it.** "
      f"Truly tainted means at least {d['material_share']:.0%} of inflow from a serious "
      f"source within {d['proximate_hops']} transfers. Latent taint under that line is "
      "outside the positive class and outside the gate. On error-free features the engine "
      f"auto-clears {mp['auto_cleared_error_free']:,} of {mp['total']:,} "
      f"`moderate_proximate` addresses and {md['auto_cleared_error_free']:,} of "
      f"{md['total']:,} `material_distant` addresses (7.5). Whether those clears are "
      "acceptable is a policy decision for the deploying institution; this harness "
      "measures them and does not settle it.")
    A("- **The structural gate is not a robustness claim.** It establishes that misses "
      "come from wrong inputs. It does not make wrong inputs tolerable. The engine has no "
      "defence against a wrong category label or a spurious commingling flag, so the "
      "attribution feed must be validated in its own right. Calibrate against labelled "
      "cases (`tuning.md`).")
    A("- **What the rule set is for.** Across the six seeds in 7.6 the rule set had fewer "
      f"misses than a bare exposure cutoff on {six_all['seeds_with_fewer_misses_than_cutoff']} "
      f"of {len(six_all['seeds'])} and beat it outright on {six_all['seeds_beating_cutoff']}. "
      f"On the run seed {len(redundant_clear_triggers(stress['clause_audit']))} of its "
      f"{CLEAR_TRIGGERS} clearing triggers never clear an address the cutoff keeps (7.7). "
      "Its value is the stated "
      "reason and cause code on every disposition, the review / escalate split and the hold "
      "on unpublished distance. None of those is scored by the head-to-head, and none is an "
      "accuracy claim.")
    A("- **The held-out seeds share the generator.** Seeds "
      f"{_seed_span(stress['six_seed']['held_out_seeds'])} were held out of the redesign "
      "work, not out of the model of the world. They show the results do not depend on "
      "which seeds were examined. They cannot show the results would survive a different "
      "latent model, a different materiality definition or different error rates.")
    A("- The engine dispositions; the freeze / SAR / off-boarding decision is a "
      "documented human action.")
    A("- A transparent reference implementation, not a production control.")
    A("")
    A("## 10. Reproduction")
    A("```bash")
    extra = ("" if stress["addresses"] == STRESS_ADDRESSES_DEFAULT
             else f" --stress-addresses {stress['addresses']}")
    A(f"python3 run_validation.py --seed {manifest['seed']} --addresses {manifest['addresses']}{extra}")
    A("```")
    A("")
    return "\n".join(L)


def write_evidence(out_dir, op, sweep, manifest, report, baseline, stress):
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"operating_point": op, "constructed_naive_cutoff": baseline,
               "stress_population": stress, "manifest": manifest},
              open(os.path.join(out_dir, "metrics.json"), "w"), indent=2)
    with open(os.path.join(out_dir, "threshold-sweep.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(sweep[0].keys())); w.writeheader(); w.writerows(sweep)
    c = op["confusion"]
    with open(os.path.join(out_dir, "confusion-matrix.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["", "predicted_high_risk", "predicted_cleared"])
        w.writerow(["actual_high_risk", c["tp"], c["fn"]])
        w.writerow(["actual_low_risk", c["fp"], c["tn"]])
    json.dump(manifest, open(os.path.join(out_dir, "run-manifest.json"), "w"), indent=2)
    open(os.path.join(out_dir, "VALIDATION-REPORT.md"), "w").write(report)


def run_once(n, seed, config):
    rows = generate(n, seed)
    records = score_population(rows, config)
    return operating_point(records), threshold_sweep(records), records


def absent_distance_gate(config):
    """Absent hop distance must never auto-clear material, unbroken illicit exposure.

    This population never produces such a row — an address with no traceable path is
    already cleared by the severity guard — so the branch is unreachable from the
    generator and a population-level metric cannot verify it. It becomes reachable the
    moment a caller maps real vendor material, where exposure exports commonly publish
    only a binary direct/indirect flag and no numeric depth. An unexercised safety
    branch is not a verified one, so construct the case directly and assert on it.

    Returns a list of failure strings; empty means the gate passed.
    """
    failures = []
    probe = S.AddressAlert(
        address="0xPROBE", top_category="mixer", exposure=0.90, hops=None,
        amount_fraction=0.85, via_breaker=False, direction="outbound",
    )
    d = S.score_address(probe, config)
    if d.decision == "AUTO_CLEAR":
        failures.append(
            "material unbroken mixer exposure with unpublished hop distance was "
            f"AUTO_CLEARed — reason: {d.reason}")

    # The converse must still hold: a genuinely remote source is still clearable.
    remote = S.AddressAlert(
        address="0xREMOTE", top_category="mixer", exposure=0.02,
        hops=config.max_actionable_hops + 2, amount_fraction=0.85,
        via_breaker=False, direction="outbound",
    )
    if S.score_address(remote, config).decision != "AUTO_CLEAR":
        failures.append("a provably remote source stopped being clearable — the "
                        "de-remoteness clear cause regressed")
    return failures


def print_stress(stress, label):
    obs = stress["rule_set"]["observed"]
    naive = stress["naive_baseline"]["observed"]
    print(f"\n=== stress population ({label}, {stress['addresses']:,} addresses; latent "
          f"truth + attribution error) ===")
    print(f"truly tainted {stress['truly_tainted']:,}  misses {obs['misses']:,}  recall "
          f"{obs['recall']:.4f}  miss-rate upper bound (95%) {obs['fn_rate_upper_bound_95']:.4f}  "
          f"to a human {obs['human_reviewed']:,}")
    print("funnel:", stress["funnel"])
    print("misses by cause:", {k: v for k, v in stress["misses_by_cause"].items() if v})
    print(f"naive cutoff >= {NAIVE_EXPOSURE_CUTOFF}: misses {naive['misses']:,}  recall "
          f"{naive['recall']:.4f}  to a human {naive['human_reviewed']:,}  -> "
          f"{stress['head_to_head']['verdict']}")


def print_six_seed(stress):
    six = stress["six_seed"]
    print(f"\n=== stress head-to-head on six seeds ({six['addresses_per_seed']:,} addresses "
          "each; misses / to a human) ===")
    for r in six["rows"]:
        print(f"  seed {r['seed']} ({ROLE_LABEL[r['role']]:<8}): tainted {r['truly_tainted']:,}  "
              f"rule set {_pair(r['rule_set'])}  cutoff {_pair(r['naive_cutoff'])}  "
              f"hop limit at horizon {_pair(r['rule_set_hop_limit_at_trace_horizon'])}  "
              f"-> {r['verdict']}")
    for role in ("tuning", "held_out"):
        g = six["groups"][role]
        print(f"  {ROLE_LABEL[role]} pooled: rule set {_pair(g['rule_set'])}  cutoff "
              f"{_pair(g['naive_cutoff'])}  fewer misses than the cutoff on "
              f"{g['seeds_with_fewer_misses_than_cutoff']} of {len(g['seeds'])} seeds")
    print("redesign test (re-ranked inputs against the cutoff, pooled; misses / to a human):")
    for arm, label in RERANK_ARMS:
        for role in ("tuning_left_out", "held_out"):
            g = stress["redesign_test"]["arms"][arm]["pooled"][role]
            print(f"  {arm:<15} {ROLE_LABEL[role]:<17} cutoff {_pair(g['cutoff'])}  "
                  f"re-ranked {_pair(g['reranked'])}  -> {g['verdict']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--addresses", type=int, default=50000,
                    help="size of the constructed population")
    ap.add_argument("--stress-addresses", type=int, default=STRESS_ADDRESSES_DEFAULT,
                    help="size of the latent-truth stress population "
                         f"(default {STRESS_ADDRESSES_DEFAULT})")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--trials", type=int, default=0,
                    help="also print headline figures for both populations on N further seeds")
    ap.add_argument("--out", default=os.path.join(HERE, "evidence"))
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    if args.stress_addresses < 1:
        ap.error("--stress-addresses must be at least 1; the stress population is not optional")

    config = S.Config()
    op, sweep, records = run_once(args.addresses, args.seed, config)
    n_true = sum(r["label"] for r in records)
    c = op["confusion"]
    print(f"\n=== on-chain KYT (seed {args.seed}, {args.addresses:,} addresses) ===")
    print(f"recall {c['recall']:.4f}  FN {op['fn_count']}  FP-reduction {c['specificity']:.4f}  "
          f"review-cut {op['volume']['human_workload_reduction']:.4f}")
    print("funnel:", op["funnel"])
    print("per-category clear:", {k: v["clear_rate"] for k, v in op["per_category_clear_rate"].items()})

    baseline = constructed_baseline(records)
    stress, unattributable, cases = run_stress(args.stress_addresses, args.seed, config)
    print_stress(stress, f"seed {args.seed}")

    # The six fixed seeds. The structural gate applies to every one of them.
    stress_runs = {args.seed: (stress, cases)}
    for s in TUNING_SEEDS + HELD_OUT_SEEDS:
        if s not in stress_runs:
            st, un, cs = run_stress(args.stress_addresses, s, config)
            unattributable.extend(un)
            stress_runs[s] = (st, cs)
    stress["six_seed"] = six_seed_summary({s: stress_runs[s][0] for s in stress_runs},
                                          args.stress_addresses)
    stress["redesign_test"] = redesign_test({s: stress_runs[s][1] for s in stress_runs})
    print_six_seed(stress)

    if args.trials:
        print("\n--- multi-seed stability ---")
        trial_rows = []
        for t in range(args.trials):
            s = args.seed + 1 + t
            o, _, _ = run_once(args.addresses, s, config)
            if s in stress_runs:
                st = stress_runs[s][0]
            else:
                st, un, _ = run_stress(args.stress_addresses, s, config)
                unattributable.extend(un)
            so = st["rule_set"]["observed"]; sn = st["naive_baseline"]["observed"]
            trial_rows.append((so, sn))
            print(f"  trial seed {s}: recall {o['confusion']['recall']:.4f} FN {o['fn_count']} "
                  f"FP-red {o['confusion']['specificity']:.4f}")
            print(f"      stress: tainted {st['truly_tainted']:,}  misses {so['misses']:,}  "
                  f"recall {so['recall']:.4f}  bound {so['fn_rate_upper_bound_95']:.4f}  "
                  f"to a human {so['human_reviewed']:,}  | naive misses {sn['misses']:,}  "
                  f"to a human {sn['human_reviewed']:,}  -> {st['head_to_head']['verdict']}  "
                  f"| clears on error-free features "
                  f"{st['structural_gate']['truly_tainted_auto_cleared_on_error_free_features']}")
        every = [(stress["rule_set"]["observed"], stress["naive_baseline"]["observed"])] + trial_rows
        recalls = [so["recall"] for so, _ in every]
        naive_recalls = [sn["recall"] for _, sn in every]
        fewer = sum(1 for so, sn in every if so["misses"] < sn["misses"])
        print(f"  stress recall across {len(every)} seeds: rule set {min(recalls):.4f}-"
              f"{max(recalls):.4f}, naive cutoff {min(naive_recalls):.4f}-"
              f"{max(naive_recalls):.4f}; rule set had fewer misses than the cutoff on "
              f"{fewer} of {len(every)} seeds")

    # Every gate is evaluated and reported before the exit code is decided, so one
    # breach never hides another. Any breach exits non-zero and writes no evidence.
    breached = False
    print()
    distance_failures = absent_distance_gate(config)
    if distance_failures:
        breached = True
        print("ABSENT-DISTANCE GATE FAILED:")
        for f in distance_failures:
            print("   ", f)
    else:
        print("absent-distance gate: PASSED (unpublished hop distance does not auto-clear)")

    if op["fn_count"] > 0 or c["recall"] < FN_RECALL_FLOOR:
        breached = True
        print(f"FN-SAFETY GATE FAILED: recall {c['recall']:.4f} < {FN_RECALL_FLOOR} "
              f"({op['fn_count']} high-risk addresses auto-cleared)")
        for ex in op["fn_leaked_examples"]:
            print("   leaked:", ex)
    else:
        print("FN-safety gate: PASSED (constructed population, zero high-risk addresses "
              "auto-cleared)")

    if unattributable:
        breached = True
        print(f"STRESS STRUCTURAL GATE FAILED: {len(unattributable)} truly tainted "
              "address(es) auto-cleared on error-free features — not attributable to any "
              "injected observation error")
        for ex in unattributable[:5]:
            print("   cleared with correct inputs:", ex)
    else:
        print("stress structural gate: PASSED (no truly tainted address auto-cleared on "
              "error-free features; every stress miss is attributable to an injected error)")
    if breached:
        return 1

    manifest = {"framework": "onchain-kyt-address-risk", "seed": args.seed,
                "addresses": args.addresses, "true_risk": n_true,
                "stress_addresses": stress["addresses"], "stress_seed": stress["seed"],
                "stress_truly_tainted": stress["truly_tainted"], "git_sha": _git_sha(),
                "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}

    manifest = attest.enrich_manifest(manifest, _T0)
    if not args.no_write and args.trials == 0:
        report = render_report(op, sweep, manifest, baseline, stress, config)
        write_evidence(args.out, op, sweep, manifest, report, baseline, stress)
        print(f"\nevidence written -> {args.out}/  (all gates PASSED)")
    else:
        print("\nall gates PASSED (no evidence written)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
