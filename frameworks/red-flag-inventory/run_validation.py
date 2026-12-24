#!/usr/bin/env python3
"""
Validation harness for the red-flag inventory engine.

It scores the engine against a population whose ground truth is a LATENT concept the
engine never sees (generate_synthetic_data.py does not import the engine). The harness
exits non-zero if any structural gate is breached:

  G1  zero false merges         a candidate whose latent concept is not in the inventory
                                is never classified DUPLICATE or VARIANT
  G2  zero wrong-entry merges   a known candidate is never merged into another entry
  G3  zero bad quotes accepted  altered, stitched, paraphrased and absent quotes are rejected
  G4  zero genuine quotes lost  the quote check is not passing by rejecting everything
  G5  no mutation w/o approval  inventory bytes identical after reconciliation (memory + files)
  G6  idempotency               the same intake a second time yields zero new proposals
  G7  approval integrity        malformed, unnamed, stale and unsupported approvals are refused
  G8  log integrity             the run log chain verifies, detects tampering, and accounts
                                for every change to the inventory
  G9  horizon: no silent change a materially changed item is never reported UNCHANGED
  G10 horizon: no false link    an item is never linked to another latent matter
  G11 horizon: carry-forward    status counts conserve; a repeated scan reports no change

Reported without a gate: reviewer workload, inventory bloat, a threshold sweep, a naive
exact-string baseline, lexicon coverage and multi-seed stability (--trials).

Usage:
    python3 run_validation.py --seed 42 --entries 600 --candidates 3600 --matters 800 --trials 3
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import asdict

_T0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from _lib import attest, provenance, seeding  # noqa: E402
from _lib.metrics import Confusion, markdown_table  # noqa: E402

import engine as E  # noqa: E402
import generate_synthetic_data as G  # noqa: E402

FRAMEWORK = "red-flag-inventory"
POSITIVE_CLASS = ("candidate red flags whose latent concept is not in the inventory "
                  "(each must stay out of every existing entry)")
REVIEWER = "Ines Valcourt"          # fictional reviewer of the fictional institution
MERGED = (E.DUPLICATE, E.VARIANT)
CLASSES = (E.DUPLICATE, E.VARIANT, E.REVIEW, E.NEW, E.REJECTED)
SCORE_ONLY = dict(residual_budget=99, max_generic_residue=99, min_shared_terms=0,
                  require_numeric_agreement=False, require_order_agreement=False)
# The deliberately loosened matcher used by --negative-control: similarity alone decides.
LOOSENED = E.MatcherConfig(merge_threshold=0.60, review_threshold=0.45, **SCORE_ONLY)

CATEGORY_LABEL = {
    "novel_plain": "new concept, unrelated wording",
    "novel_same_typology": "same typology, different red flag",
    "novel_decisive_word": "one decisive word changed",
    "novel_role_reversal": "direction or roles reversed",
    "novel_decisive_threshold": "one threshold changed",
    "novel_shared_vocabulary": "new concept sharing most vocabulary",
    "novel_clause_changed": "qualifying clause added or removed",
    "duplicate_exact": "same source, same quote",
    "duplicate_reflowed": "same source, same quote, re-flowed or re-typed",
    "variant_verbatim_new_source": "same wording, new source",
    "variant_reordered": "same concept, clauses reordered",
    "variant_synonym": "same concept, synonyms substituted",
    "variant_amount": "same concept, threshold clause re-phrased",
    "variant_context": "same concept, different surrounding context",
    "variant_full": "same concept, fully re-rendered",
}
HORIZON_FATES = ("unchanged_verbatim", "unchanged_reworded", "material", "new", "new_twin")
HORIZON_STATUSES = ("UNCHANGED", "UPDATED", "REVIEW", "NEW")


def _rate(part, whole):
    return round(part / whole, 6) if whole else 0.0


def _pct(value):
    return "%.1f%%" % (100.0 * value)


def _bound(exposures, failures):
    if exposures < 1:
        return None
    return round(attest.failure_rate_bound(exposures, failures)["upper_bound"], 8)


def gate(gates, gate_id, claim, exposures, failures):
    gates.append({"id": gate_id, "claim": claim, "exposures": exposures, "failures": failures,
                  "passed": failures == 0 and exposures > 0,
                  "upper_bound_95": _bound(exposures, failures) if failures == 0 else None})


# =============================================================================================
# Reconciliation scored against the latent truth
# =============================================================================================
def score_reconcile(run, truth):
    table, novel, known, bad, genuine = {}, [0, 0], [0, 0, 0, 0, 0], [0, 0], [0, 0]
    suggestion = [0, 0]
    cells = {}
    for result in run["results"]:
        t = truth[result["candidate_id"]]
        cls = result["classification"]
        name = "unverifiable: " + t["bad_kind"] if t["class"] == "bad_quote" else t["category"]
        row = table.setdefault(name, dict.fromkeys(CLASSES, 0))
        row[cls] += 1
        if t["class"] == "bad_quote":
            ground = "unverifiable_quote"
            bad[0] += 1
            bad[1] += cls != E.REJECTED
        else:
            genuine[0] += 1
            genuine[1] += cls == E.REJECTED
            if t["class"] == "novel":
                ground = "novel"
                novel[0] += 1
                novel[1] += cls in MERGED
            else:
                ground = "known_duplicate" if t["category"].startswith("duplicate") else "known_variant"
                known[0] += 1
                if cls in MERGED:
                    known[1 if result["matched_flag_id"] == t["true_flag_id"] else 2] += 1
                elif cls == E.REVIEW:
                    known[3] += 1
                    suggestion[0] += 1
                    suggestion[1] += result["matched_flag_id"] == t["true_flag_id"]
                elif cls == E.NEW:
                    known[4] += 1
        cells[(ground, cls)] = cells.get((ground, cls), 0) + 1
    order = list(CATEGORY_LABEL) + sorted(n for n in table if n.startswith("unverifiable"))
    per_category = []
    for name in order:
        if name not in table:
            continue
        row = table[name]
        per_category.append({"category": name, "description": CATEGORY_LABEL.get(name, "quote not in the source"),
                             "n": sum(row.values()), **row})
    novel_review = sum(r[E.REVIEW] for r in per_category if r["category"].startswith("novel"))
    novel_new = sum(r[E.NEW] for r in per_category if r["category"].startswith("novel"))
    dup_rows = [r for r in per_category if r["category"].startswith("duplicate")]
    var_rows = [r for r in per_category if r["category"].startswith("variant")]
    variants = sum(r["n"] for r in var_rows)
    return {
        "per_category": per_category, "cells": cells,
        "novel": novel[0], "false_merges": novel[1],
        "known": known[0], "known_merged_correct": known[1], "wrong_entry_merges": known[2],
        "known_to_review": known[3], "known_to_new": known[4],
        "review_suggestion_correct": suggestion[1], "review_suggestions": suggestion[0],
        "bad_quotes": bad[0], "bad_quotes_accepted": bad[1],
        "genuine_quotes": genuine[0], "genuine_quotes_rejected": genuine[1],
        "novel_to_review": novel_review, "novel_to_new": novel_new,
        "duplicates": sum(r["n"] for r in dup_rows),
        "duplicates_recognised": sum(r[E.DUPLICATE] for r in dup_rows),
        "variants": variants,
        "variants_merged": sum(r[E.VARIANT] + r[E.DUPLICATE] for r in var_rows),
        "variants_to_review": sum(r[E.REVIEW] for r in var_rows),
        "variants_to_new": sum(r[E.NEW] for r in var_rows),
    }


def sweep_reconcile(run, truth, config):
    """Re-decide every proposal from its recorded comparisons under alternative settings."""
    cases = [(truth[r["candidate_id"]], r["compared"]) for r in run["results"]
             if r["disposition"] == E.PROPOSED]
    base = asdict(config)

    def cfg(**changes):
        return E.MatcherConfig(**dict(base, **changes))

    settings = [
        ("merge_rule", "deployed: same canonical form", config),
        ("merge_rule", "order guard off (same terms and numbers, any order)", cfg(require_order_agreement=False)),
        ("merge_rule", "order guard off, 1 unmatched term per side", cfg(require_order_agreement=False, residual_budget=1)),
        ("merge_rule", "order guard off, 2 unmatched terms per side", cfg(require_order_agreement=False, residual_budget=2)),
        ("merge_rule", "order and number guards off", cfg(require_order_agreement=False, require_numeric_agreement=False)),
    ]
    for threshold in (0.95, 0.90, 0.85, 0.80, 0.70, 0.60, 0.50):
        settings.append(("similarity_only", "merge at score >= %.2f, no guards" % threshold,
                         cfg(merge_threshold=threshold, review_threshold=min(threshold, base["review_threshold"]),
                             **SCORE_ONLY)))
    for threshold in (0.30, 0.40, 0.45, 0.50, 0.60, 0.70):
        settings.append(("review_threshold", "review at score >= %.2f" % threshold, cfg(review_threshold=threshold)))
    rows = []
    for family, label, setting in settings:
        row = {"family": family, "setting": label, "false_merges": 0, "wrong_entry_merges": 0,
               "variants_merged": 0, "known_to_review": 0, "known_to_new": 0,
               "novel_to_review": 0, "novel_to_new": 0}
        variants = 0
        for t, compared in cases:
            outcome, matched, _reasons, _ev = E.decide(compared, setting)
            if t["class"] == "novel":
                key = {"MERGE": "false_merges", E.REVIEW: "novel_to_review", E.NEW: "novel_to_new"}[outcome]
            else:
                variants += 1
                if outcome == "MERGE":
                    key = "variants_merged" if matched == t["true_flag_id"] else "wrong_entry_merges"
                else:
                    key = "known_to_review" if outcome == E.REVIEW else "known_to_new"
            row[key] += 1
        row["variant_merge_rate"] = _rate(row["variants_merged"], variants)
        rows.append(row)
    return rows


def naive_baseline(population):
    """Exact match on the normalized string (case, whitespace, typographic quote marks):
    a match is merged, anything else is proposed as a new entry. No quote check, no review."""
    known = {}
    for entry in population["inventory"]["entries"]:
        for text in [entry["statement"]] + [s["quote"] for s in entry["sources"]]:
            known.setdefault(E.strict_text(text), entry["flag_id"])
    truth = population["truth"]["candidates"]
    out = {"false_merges": 0, "known_merged": 0, "wrong_entry_merges": 0, "known_proposed_new": 0,
           "novel_proposed_new": 0, "bad_quotes_accepted": 0, "sent_to_review": 0}
    for candidate in population["intake"]["candidates"]:
        t = truth[candidate["candidate_id"]]
        hit = known.get(E.strict_text(candidate["quote"]))
        if t["class"] == "bad_quote":
            out["bad_quotes_accepted"] += 1
        elif t["class"] == "novel":
            out["false_merges" if hit else "novel_proposed_new"] += 1
        elif hit:
            out["known_merged" if hit == t["true_flag_id"] else "wrong_entry_merges"] += 1
        else:
            out["known_proposed_new"] += 1
    return out


def lexicon_coverage():
    """Share of the generator's same-meaning surface pairs the engine reduces to one form.
    A value near 100% would mean the matcher's lexicon mirrors the generator; it does not."""
    slots = {}
    for slot, _value, left, right in G.same_value_surface_pairs():
        row = slots.setdefault(slot, [0, 0])
        row[0] += 1
        row[1] += E.signature(left).stream == E.signature(right).stream
    rows = [{"slot": slot, "pairs": n, "reduced_to_one_form": hit, "coverage": _rate(hit, n)}
            for slot, (n, hit) in sorted(slots.items())]
    total = sum(r["pairs"] for r in rows)
    covered = sum(r["reduced_to_one_form"] for r in rows)
    return {"by_slot": rows, "pairs": total, "reduced_to_one_form": covered, "coverage": _rate(covered, total)}


# =============================================================================================
# Proposals, approval and the run log
# =============================================================================================
def oracle_approval(run, truth, inventory_sha):
    """A reviewer who knows the latent truth decides every proposal: known -> ATTACH to the
    right entry, a new concept -> CREATE once, its repeats in the same intake -> REJECT."""
    decisions, created, tally = [], set(), {"ACCEPT": 0, "ATTACH": 0, "CREATE": 0, "REJECT": 0}
    attaches = 0
    for proposal in E.new_proposals(run):
        t = truth[proposal["candidate_id"]]
        decision = {"proposal_id": proposal["proposal_id"]}
        if t["class"] == "known":
            if proposal["classification"] == E.VARIANT:
                decision["decision"] = "ACCEPT"
            else:
                decision.update(decision="ATTACH", flag_id=t["true_flag_id"])
        elif t["concept_id"] in created:
            decision.update(decision="REJECT", note="same new red flag as an earlier proposal in this intake")
        else:
            created.add(t["concept_id"])
            decision["decision"] = "ACCEPT" if proposal["classification"] == E.NEW else "CREATE"
        tally[decision["decision"]] += 1
        attaches += t["class"] == "known"
        decisions.append(decision)
    approval = {"approval_id": "APR-2026-0001", "reviewer": REVIEWER, "decided": "2026-03-04",
                "run_id": run["run_id"], "inventory_sha256": inventory_sha, "decisions": decisions}
    return approval, tally, {"entries": len(created), "sources": attaches + len(created)}


def refusal_checks(inventory, run, approval, later_inventory):
    """Every one of these must raise ValueError and leave the inventory untouched."""
    pristine = E.canonical_bytes(inventory)
    review = next((p for p in E.new_proposals(run) if p["classification"] == E.REVIEW), None)
    first = approval["decisions"][0]
    attempts = [
        ("blank reviewer", dict(approval, reviewer=""), inventory),
        ("placeholder reviewer 'system'", dict(approval, reviewer="system"), inventory),
        ("placeholder reviewer 'auto'", dict(approval, reviewer="Auto"), inventory),
        ("approval for another run", dict(approval, run_id="RUN-0000000000000000"), inventory),
        ("approval bound to another inventory hash", dict(approval, inventory_sha256="0" * 64), inventory),
        ("approval replayed after the inventory changed", approval, later_inventory),
        ("decision on an unknown proposal", dict(approval, decisions=[{"proposal_id": "P-ffffffffffffffff",
                                                                    "decision": "ACCEPT"}]), inventory),
        ("ATTACH to a flag that does not exist", dict(approval, decisions=[dict(first, decision="ATTACH",
                                                                               flag_id="RF-999999")]), inventory),
        ("one proposal decided twice", dict(approval, decisions=[first, first]), inventory),
        ("unknown decision verb", dict(approval, decisions=[dict(first, decision="MERGE")]), inventory),
        ("malformed decision date", dict(approval, decided="04/03/2026"), inventory),
        ("no decisions", dict(approval, decisions=[]), inventory),
    ]
    if review is not None:
        attempts.append(("ACCEPT on a REVIEW proposal", dict(approval, decisions=[
            {"proposal_id": review["proposal_id"], "decision": "ACCEPT"}]), inventory))
    later = E.canonical_bytes(later_inventory)
    rows = []
    for label, record, target in attempts:
        try:
            E.apply_approval(target, run, record)
            refused = False
        except ValueError:
            refused = True
        rows.append({"attempt": label, "refused": refused})
    untouched = E.canonical_bytes(inventory) == pristine and E.canonical_bytes(later_inventory) == later
    return [dict(row, refused=row["refused"] and untouched) for row in rows]


def approval_flow(population, run, config):
    """Reconcile twice, approve, reconcile again — all in memory, on the full intake."""
    inventory = population["inventory"]
    candidates = population["intake"]["candidates"]
    truth = population["truth"]["candidates"]
    pristine = E.canonical_bytes(inventory)
    sha_before = E.content_sha256(inventory)
    log = []
    E.append_entry(log, E.reconcile_log_payload(run))
    rerun = E.reconcile(inventory, candidates, prior_log=log, config=config)
    E.append_entry(log, E.reconcile_log_payload(rerun))
    unchanged = E.canonical_bytes(inventory) == pristine
    approval, tally, expected = oracle_approval(run, truth, sha_before)
    updated, payload = E.apply_approval(inventory, run, approval)
    E.append_entry(log, payload)
    input_untouched = E.canonical_bytes(inventory) == pristine
    refusals = refusal_checks(inventory, run, approval, updated)
    after = E.reconcile(updated, candidates, prior_log=log, config=config)
    E.append_entry(log, E.reconcile_log_payload(after))

    # Every change to the inventory must be accounted for by the log.
    proposed = {r["proposal_id"] for entry in log if entry["kind"] == "RECONCILE" for r in entry["results"]
                if r["disposition"] == E.PROPOSED}
    decided = {d["proposal_id"]: d for entry in log if entry["kind"] == "APPROVAL" for d in entry["decisions"]}
    before_sources = {e["flag_id"]: len(e["sources"]) for e in inventory["entries"]}
    added_entries = added_sources = untraceable = 0
    for entry in updated["entries"]:
        fresh = entry["flag_id"] not in before_sources
        added_entries += fresh
        for source in entry["sources"][0 if fresh else before_sources[entry["flag_id"]]:]:
            added_sources += 1
            stamp = source.get("added", {})
            decision = decided.get(stamp.get("proposal_id"))
            ok = (decision is not None and stamp.get("proposal_id") in proposed
                  and decision["flag_id"] == entry["flag_id"] and stamp.get("reviewer") == REVIEWER
                  and decision["quote_sha256"] == E.quote_sha256(source["quote"]))
            untraceable += not ok
    chain_links = (payload["inventory_sha256_before"] == sha_before == run["inventory_sha256"]
                   and payload["inventory_sha256_after"] == E.content_sha256(updated) == after["inventory_sha256"])
    tampered = []
    edited = copy.deepcopy(log)
    edited[2]["reviewer"] = "Someone Else"
    tampered.append(("approval entry edited", not E.verify_chain(edited)))
    tampered.append(("entry removed", not E.verify_chain(log[:1] + log[2:])))
    tampered.append(("entries reordered", not E.verify_chain([log[1], log[0]] + log[2:])))
    recount = copy.deepcopy(log)
    recount[0]["counts"] = dict(recount[0]["counts"], NEW=0)
    tampered.append(("proposal counts edited", not E.verify_chain(recount)))
    return {
        "inventory_bytes_unchanged_after_reconcile": unchanged,
        "input_inventory_untouched_by_apply": input_untouched,
        "proposals_first_run": len(E.new_proposals(run)),
        "proposals_second_run": len(E.new_proposals(rerun)),
        "proposals_after_full_approval": len(E.new_proposals(after)),
        "decisions": tally, "entries_added": added_entries, "sources_added": added_sources,
        "expected_entries_added": expected["entries"], "expected_sources_added": expected["sources"],
        "inventory_version_after": updated["version"],
        "untraceable_additions": untraceable, "hash_links_consistent": chain_links,
        "log_entries": len(log), "log_chain_verified": E.verify_chain(log),
        "tamper_checks": [{"tamper": name, "detected": ok} for name, ok in tampered],
        "refusals": refusals,
        "after_approval_counts": after["counts"],
    }


def file_flow(population, config, size=400):
    """The same guarantees through the file-level commands, on a slice of the intake."""
    workdir = tempfile.mkdtemp(prefix="rfi-validation-")
    try:
        paths = {name: os.path.join(workdir, name) for name in (
            "inventory.json", "candidates.json", "run.log", "proposals-1.json", "proposals-2.json",
            "approval.json", "inventory-next.json")}
        E.write_json(paths["inventory.json"], population["inventory"])
        E.write_json(paths["candidates.json"], {"candidates": population["intake"]["candidates"][:size]})

        def digest(name):
            with open(paths[name], "rb") as handle:
                return provenance.sha256_bytes(handle.read())

        snapshots = [digest("inventory.json")]
        first = E.reconcile_files(paths["inventory.json"], paths["candidates.json"], paths["run.log"],
                                  paths["proposals-1.json"], "validation", config)
        snapshots.append(digest("inventory.json"))
        second = E.reconcile_files(paths["inventory.json"], paths["candidates.json"], paths["run.log"],
                                   paths["proposals-2.json"], "validation", config)
        snapshots.append(digest("inventory.json"))
        accept = [{"proposal_id": p["proposal_id"], "decision": "ACCEPT"} for p in E.new_proposals(first)
                  if p["classification"] in (E.VARIANT, E.NEW)]
        E.write_json(paths["approval.json"], {
            "approval_id": "APR-2026-0002", "reviewer": REVIEWER, "decided": "2026-03-04",
            "run_id": first["run_id"], "inventory_sha256": first["inventory_sha256"], "decisions": accept})
        E.apply_files(paths["inventory.json"], paths["proposals-1.json"], paths["approval.json"],
                      paths["run.log"], paths["inventory-next.json"])
        snapshots.append(digest("inventory.json"))
        log = E.read_log(paths["run.log"])
        return {
            "candidates": min(size, len(population["intake"]["candidates"])),
            "inventory_file_sha256": snapshots[0],
            "inventory_file_unchanged": len(set(snapshots)) == 1,
            "approved_inventory_written_separately": digest("inventory-next.json") != snapshots[0],
            "proposals_first_run": len(E.new_proposals(first)),
            "proposals_second_run": len(E.new_proposals(second)),
            "decisions_applied": len(accept),
            "log_entries": len(log), "log_chain_verified": E.verify_chain(log) and len(log) == 3,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# =============================================================================================
# Horizon mode scored against the latent truth
# =============================================================================================
def horizon_eval(population, config, detail=True):
    truth = population["truth"]["horizon"]
    scans = population["horizon_scans"]["scans"]
    log, latent_of, per_scan = None, {}, []
    fates = {fate: dict.fromkeys(HORIZON_STATUSES, 0) for fate in HORIZON_FATES}
    changes, update_classes, similar = {}, {}, []
    material = material_unchanged = linked = false_links = conservation_breaks = 0
    for at, scan in enumerate(scans):
        matters_before = len(log["matters"]) if log else 0
        report, log = E.horizon_scan(log, scan["items"], scan["scan_date"], config)
        counts = report["counts"]
        seen_matters = set()
        for record in report["dispositions"]:
            t = truth[record["item_id"]]
            seen_matters.add(record["matter_id"])
            if record["status"] in (E.NEW, E.REVIEW):
                latent_of[record["matter_id"]] = t["latent_matter"]
            else:
                linked += 1
                false_links += latent_of[record["matter_id"]] != t["latent_matter"]
            if at == 0:
                continue
            fates[t["fate"]][record["status"]] += 1
            if t["fate"] == "material":
                material += 1
                material_unchanged += record["status"] == "UNCHANGED"
                row = changes.setdefault(t["change"], dict.fromkeys(HORIZON_STATUSES, 0))
                row[record["status"]] += 1
            if record["status"] == "UPDATED":
                row = update_classes.setdefault(t["fate"], {})
                key = "+".join(record["change_classes"])
                row[key] = row.get(key, 0) + 1
            if record["text_similarity"] is not None and t["fate"] in ("material", "unchanged_reworded"):
                similar.append((t["fate"], "FIELD" in record["change_classes"], record["text_similarity"]))
        conserved = (
            counts["NEW"] + counts["REVIEW"] + counts["UPDATED"] + counts["UNCHANGED"] == len(scan["items"])
            and len(log["matters"]) == matters_before + counts["NEW"] + counts["REVIEW"]
            and counts["NOT_SEEN"] == len(log["matters"]) - len(seen_matters)
            and len(seen_matters) == len(scan["items"])
            and len(report["changed"]) == len(scan["items"]) - counts["UNCHANGED"])
        conservation_breaks += not conserved
        per_scan.append({"scan_date": scan["scan_date"], "items": len(scan["items"]), **counts,
                         "reported_to_reader": len(report["changed"])})
    out = {"scans": per_scan, "material": material, "material_reported_unchanged": material_unchanged,
           "linked_items": linked, "false_links": false_links, "conservation_breaks": conservation_breaks,
           "matters_in_log": len(log["matters"])}
    if not detail:
        return out
    log_sha = E.content_sha256(log)
    again, relog = E.horizon_scan(log, scans[-1]["items"], scans[-1]["scan_date"], config)
    out["rescan"] = {"items": len(scans[-1]["items"]),
                     "not_unchanged": len(scans[-1]["items"]) - again["counts"]["UNCHANGED"],
                     "matters_added": len(relog["matters"]) - len(log["matters"]),
                     "prior_log_untouched": E.content_sha256(log) == log_sha,
                     "scan_chain_verified": E.verify_chain(relog["scans"])}
    out["by_fate"] = [{"fate": fate, "n": sum(row.values()), **row} for fate, row in fates.items()]
    out["material_by_change"] = [{"change": name, "n": sum(row.values()), **row}
                                 for name, row in sorted(changes.items())]
    out["update_classes_by_fate"] = {fate: dict(sorted(row.items())) for fate, row in sorted(update_classes.items())}
    out["material_updates_labelled_wording_only"] = update_classes.get("material", {}).get("WORDING", 0)
    verbatim, reworded = fates["unchanged_verbatim"], fates["unchanged_reworded"]
    out["unchanged_verbatim_suppressed"] = verbatim["UNCHANGED"]
    out["unchanged_verbatim_total"] = sum(verbatim.values())
    out["reworded_total"] = sum(reworded.values())
    out["reworded_reported"] = sum(reworded.values()) - reworded["UNCHANGED"]
    out["material_linked_and_reported_updated"] = fates["material"]["UPDATED"]
    out["material_reported_as_review_or_new"] = fates["material"]["REVIEW"] + fates["material"]["NEW"]
    rule = [{"rule": "deployed: equal text and fields", "material_reported_unchanged": material_unchanged,
             "reworded_suppressed": reworded["UNCHANGED"]}]
    for threshold in (1.0, 0.95, 0.90, 0.85, 0.80, 0.70):
        rule.append({
            "rule": "fields equal and term similarity >= %.2f" % threshold,
            "material_reported_unchanged": sum(1 for fate, field, s in similar
                                               if fate == "material" and not field and s >= threshold),
            "reworded_suppressed": sum(1 for fate, field, s in similar
                                       if fate == "unchanged_reworded" and not field and s >= threshold)})
    out["unchanged_rule_sweep"] = rule
    return out


# =============================================================================================
# One population end to end
# =============================================================================================
def evaluate(seed, args, config, detail=True):
    population = G.build_population(seed, args.entries, args.candidates, args.matters)
    truth = population["truth"]["candidates"]
    pristine = E.canonical_bytes(population["inventory"])
    run = E.reconcile(population["inventory"], population["intake"]["candidates"], config=config,
                      run_label="validation seed %d" % seed)
    scored = score_reconcile(run, truth)
    scored["inventory_bytes_unchanged"] = E.canonical_bytes(population["inventory"]) == pristine
    horizon = horizon_eval(population, config, detail)
    if not detail:
        return {"seed": seed, "scored": scored, "horizon": horizon}
    return {"seed": seed, "population": population, "run": run, "scored": scored, "horizon": horizon,
            "sweep": sweep_reconcile(run, truth, config), "baseline": naive_baseline(population),
            "flow": approval_flow(population, run, config), "files": file_flow(population, config)}


def build_gates(result):
    s, flow, files, h = result["scored"], result["flow"], result["files"], result["horizon"]
    gates = []
    gate(gates, "G1", "No candidate with a latent concept outside the inventory is classified DUPLICATE or VARIANT",
         s["novel"], s["false_merges"])
    gate(gates, "G2", "No known candidate is merged into an entry other than its own",
         s["known_merged_correct"] + s["wrong_entry_merges"], s["wrong_entry_merges"])
    gate(gates, "G3", "No altered, stitched, paraphrased or absent quote is accepted",
         s["bad_quotes"], s["bad_quotes_accepted"])
    gate(gates, "G4", "No genuine verbatim quote is rejected", s["genuine_quotes"], s["genuine_quotes_rejected"])
    mutation = [s["inventory_bytes_unchanged"], flow["inventory_bytes_unchanged_after_reconcile"],
                flow["input_inventory_untouched_by_apply"], files["inventory_file_unchanged"],
                files["approved_inventory_written_separately"]]
    gate(gates, "G5", "Without an approval record the inventory is byte-identical after a run (memory and file)",
         len(mutation), mutation.count(False))
    repeat = [flow["proposals_second_run"], files["proposals_second_run"], flow["proposals_after_full_approval"]]
    gate(gates, "G6", "The same intake a second time yields zero new proposals (before and after approval)",
         flow["proposals_first_run"], sum(repeat))
    gate(gates, "G7", "Unnamed, stale, mismatched and unsupported approvals are refused and change nothing",
         len(flow["refusals"]), sum(1 for r in flow["refusals"] if not r["refused"]))
    log_checks = [flow["log_chain_verified"], files["log_chain_verified"], flow["hash_links_consistent"],
                  flow["untraceable_additions"] == 0,
                  flow["entries_added"] == flow["expected_entries_added"],
                  flow["sources_added"] == flow["expected_sources_added"]]
    log_checks += [t["detected"] for t in flow["tamper_checks"]]
    gate(gates, "G8", "The run log chain verifies, detects tampering and accounts for every inventory change",
         len(log_checks), log_checks.count(False))
    gate(gates, "G9", "Horizon: a materially changed item is never reported UNCHANGED",
         h["material"], h["material_reported_unchanged"])
    gate(gates, "G10", "Horizon: no item is linked to a matter of a different latent matter",
         h["linked_items"], h["false_links"])
    carry = [h["conservation_breaks"] == 0, h["rescan"]["not_unchanged"] == 0, h["rescan"]["matters_added"] == 0,
             h["rescan"]["prior_log_untouched"], h["rescan"]["scan_chain_verified"]]
    gate(gates, "G11", "Horizon: status counts conserve across scans and a repeated scan reports no change",
         len(carry), carry.count(False))
    return gates


def run_trials(primary, args, config):
    rows = []
    for seed in seeding.trial_seeds(args.seed, args.trials):
        r = primary if seed == primary["seed"] else evaluate(seed, args, config, detail=False)
        s, h = r["scored"], r["horizon"]
        rows.append({
            "seed": seed, "novel": s["novel"], "false_merges": s["false_merges"],
            "wrong_entry_merges": s["wrong_entry_merges"], "bad_quotes": s["bad_quotes"],
            "bad_quotes_accepted": s["bad_quotes_accepted"],
            "genuine_quotes_rejected": s["genuine_quotes_rejected"],
            "variant_merge_rate": _rate(s["variants_merged"], s["variants"]),
            "known_to_review_rate": _rate(s["known_to_review"], s["known"]),
            "known_to_new_rate": _rate(s["known_to_new"], s["known"]),
            "novel_to_review_rate": _rate(s["novel_to_review"], s["novel"]),
            "horizon_material": h["material"], "horizon_material_unchanged": h["material_reported_unchanged"],
            "horizon_false_links": h["false_links"], "horizon_conservation_breaks": h["conservation_breaks"],
        })
    zero_keys = ("false_merges", "wrong_entry_merges", "bad_quotes_accepted", "genuine_quotes_rejected",
                 "horizon_material_unchanged", "horizon_false_links", "horizon_conservation_breaks")
    breaches = sum(row[k] for row in rows for k in zero_keys)
    spread = {}
    for key in ("variant_merge_rate", "known_to_review_rate", "known_to_new_rate", "novel_to_review_rate"):
        values = [row[key] for row in rows]
        spread[key] = {"min": min(values), "max": max(values), "mean": round(sum(values) / len(values), 6)}
    novel = sum(row["novel"] for row in rows)
    material = sum(row["horizon_material"] for row in rows)
    return {"trials": len(rows), "seeds": [row["seed"] for row in rows], "rows": rows, "gate_breaches": breaches,
            "spread": spread,
            "pooled": {"novel": novel, "false_merges": sum(row["false_merges"] for row in rows),
                       "false_merge_upper_bound_95": _bound(novel, 0) if breaches == 0 else None,
                       "horizon_material": material,
                       "horizon_material_unchanged": sum(row["horizon_material_unchanged"] for row in rows),
                       "horizon_upper_bound_95": _bound(material, 0) if breaches == 0 else None}}


def sample_proposals(result):
    """One real proposal per outcome, as the engine emitted it — the worked examples."""
    truth = result["population"]["truth"]["candidates"]
    statements = {e["flag_id"]: e["statement"] for e in result["population"]["inventory"]["entries"]}
    wanted = [("VARIANT", "variant_reordered"), ("VARIANT", "variant_synonym"), ("REVIEW", "novel_role_reversal"),
              ("REVIEW", "novel_decisive_threshold"), ("REVIEW", "variant_synonym"), ("NEW", "novel_plain"),
              ("DUPLICATE", "duplicate_reflowed"), ("REJECTED_QUOTE", "bad_quote")]
    out = []
    for classification, category in wanted:
        for r in result["run"]["results"]:
            t = truth[r["candidate_id"]]
            if r["classification"] == classification and t["category"] == category:
                item = {k: v for k, v in r.items() if k != "compared"}
                item["matched_statement"] = statements.get(r["matched_flag_id"], "")
                item["latent_truth"] = {k: t[k] for k in ("class", "category", "bad_kind", "true_flag_id")}
                out.append(item)
                break
    return out


# =============================================================================================
# Evidence
# =============================================================================================
def build_metrics(result, gates, trials, manifest, config):
    s = result["scored"]
    confusion = Confusion(tp=s["novel"] - s["false_merges"], fp=s["known_to_review"] + s["known_to_new"],
                          tn=s["known_merged_correct"], fn=s["false_merges"]).as_dict()
    fn_bound = attest.false_negative_bound(s["novel"] - s["false_merges"], s["false_merges"])
    b = result["baseline"]
    return {
        "framework": FRAMEWORK,
        "positive_class": POSITIVE_CLASS,
        "manifest": manifest,
        "population": {
            "inventory_entries": len(result["population"]["inventory"]["entries"]),
            "candidates": len(result["population"]["intake"]["candidates"]),
            "novel": s["novel"], "known": s["known"], "known_duplicates": s["duplicates"],
            "known_variants": s["variants"], "unverifiable_quotes": s["bad_quotes"],
            "horizon_items_per_scan": [row["items"] for row in result["horizon"]["scans"]],
        },
        "operating_point": {
            "config": asdict(config), "counts": result["run"]["counts"], "confusion": confusion,
            "bound": {k: fn_bound[k] for k in ("fn_rate_upper_bound", "recall_lower_bound")},
            "reading": "positive = latent concept not in the inventory; detected = kept out of every "
                       "existing entry (NEW or REVIEW); fn = false merge; fp = known flag not auto-merged",
        },
        "gates": gates,
        "quote_verification": {k: s[k] for k in ("bad_quotes", "bad_quotes_accepted", "genuine_quotes",
                                                 "genuine_quotes_rejected")},
        "per_category": s["per_category"],
        "review_burden": {
            "known": s["known"], "duplicates": s["duplicates"], "duplicates_recognised": s["duplicates_recognised"],
            "variants": s["variants"], "variants_auto_merged": s["variants_merged"],
            "variants_to_review": s["variants_to_review"], "variants_to_new": s["variants_to_new"],
            "variant_auto_merge_rate": _rate(s["variants_merged"], s["variants"]),
            "known_to_review": s["known_to_review"], "known_to_new": s["known_to_new"],
            "review_suggestions": s["review_suggestions"],
            "review_suggestion_correct": s["review_suggestion_correct"],
            "review_suggestion_accuracy": _rate(s["review_suggestion_correct"], s["review_suggestions"]),
            "novel_to_review": s["novel_to_review"], "novel_to_new": s["novel_to_new"],
            "review_queue": s["known_to_review"] + s["novel_to_review"],
            "review_queue_share_of_verified": _rate(s["known_to_review"] + s["novel_to_review"],
                                                    s["genuine_quotes"]),
        },
        "baseline": dict(b, description="exact match on the normalized string; no quote check; no review",
                         engine_known_to_new=s["known_to_new"], engine_known_to_review=s["known_to_review"],
                         engine_bad_quotes_accepted=s["bad_quotes_accepted"],
                         engine_known_merged=s["known_merged_correct"]),
        "sweep": result["sweep"],
        "lexicon_coverage": lexicon_coverage(),
        "approval_flow": result["flow"],
        "file_flow": result["files"],
        "horizon": result["horizon"],
        "trials": trials,
    }


def _table(rows, columns, rename=None):
    rename = rename or {}
    shown = [{rename.get(c, c): ("{:,}".format(r[c]) if type(r[c]) is int else r[c]) for c in columns} for r in rows]
    return markdown_table(shown, [rename.get(c, c) for c in columns])


def render_report(m, command):
    man, s, op = m["manifest"], m["review_burden"], m["operating_point"]
    c, pop, h, flow, files, b = op["confusion"], m["population"], m["horizon"], m["approval_flow"], m["file_flow"], m["baseline"]
    gates = m["gates"]
    failed = [g for g in gates if not g["passed"]]
    novel = c["tp"] + c["fn"]
    L = []
    add = L.append
    add("# Validation Report — Red-Flag Inventory")
    add("")
    add("> ILLUSTRATIVE / SYNTHETIC. Every publication, issuer, quote, red flag and regulatory item in this "
        "run is generated. The numbers describe the engine on this population. They are not a claim about "
        "any real publication or about live performance.")
    add("")
    add("**Run:** seed `%d` · %s inventory entries · %s candidates · %s regulatory matters x %d scans · "
        "git `%s` · %s" % (man["seed"], "{:,}".format(man["entries"]), "{:,}".format(man["candidates"]),
                           "{:,}".format(man["matters"]), len(h["scans"]), man.get("git_sha", "unknown"),
                           man.get("generated_utc", "")))
    add("")
    add("**Headline:** %s false merges among %s candidates whose latent concept is not in the inventory; "
        "%s of %s unverifiable quotes accepted; %s of %s structural gates passed. The price of that safety is "
        "stated in section 7: %s of %s true variants were merged automatically, %s went to review and %s were "
        "proposed as new entries." % (
            c["fn"], "{:,}".format(novel), m["quote_verification"]["bad_quotes_accepted"],
            "{:,}".format(m["quote_verification"]["bad_quotes"]), len(gates) - len(failed), len(gates),
            "{:,}".format(s["variants_auto_merged"]), "{:,}".format(s["variants"]),
            "{:,}".format(s["variants_to_review"]), "{:,}".format(s["variants_to_new"])))
    add("")
    add("## 1. Methodology summary")
    add("")
    add("The engine does four things. It checks that each candidate's quote appears verbatim in the source "
        "text it cites, normalizing only whitespace and typographic quote marks. It classifies each verified "
        "candidate against the inventory as DUPLICATE (this source and quote are already recorded), VARIANT "
        "(same canonical form as a recorded wording: the same terms and numbers in the same order, after "
        "inflection, a general synonym table and scaffolding words are removed), REVIEW (similar, not the "
        "same form) or NEW. It emits proposals and changes the inventory only when an approval record from a "
        "named reviewer is applied. It appends every run and approval to a hash-chained log. A second mode "
        "applies the same matcher to regulatory-development items and carries NEW, UPDATED, UNCHANGED, "
        "REVIEW and NOT_SEEN between scans.")
    add("")
    add("The validation question is whether the matcher ever merges two different red flags. The ground "
        "truth is therefore not the engine's rule. It is a latent concept (typology, actor, behaviour, "
        "qualifier, parameter) held by the generator, which renders each concept through a paraphrase layer "
        "it owns and never imports the engine. Whether two texts are the same red flag is decided by the "
        "latent concept alone. Full method: [METHODOLOGY.md](../METHODOLOGY.md).")
    add("")
    add("## 2. Population construction")
    add("")
    add("%s inventory entries, each one latent concept. %s candidates: %s whose concept is not in the "
        "inventory, %s whose concept is (%s re-extractions of a recorded source and %s variants), and %s "
        "carrying a quote that is not a verbatim extract of its source text." % (
            "{:,}".format(pop["inventory_entries"]), "{:,}".format(pop["candidates"]), "{:,}".format(pop["novel"]),
            "{:,}".format(pop["known"]), "{:,}".format(pop["known_duplicates"]),
            "{:,}".format(pop["known_variants"]), "{:,}".format(pop["unverifiable_quotes"])))
    add("")
    add("Novel candidates are weighted toward the cases a similarity matcher gets wrong: the same sentence "
        "with one decisive word swapped (structured against unstructured, incoming against outgoing), the "
        "same sentence with its direction or roles reversed, one threshold changed, a qualifying clause added "
        "or removed, a different red flag in the same typology, and a new concept that shares most of its "
        "vocabulary with an existing entry. Known candidates range from a verbatim quote in a new publication "
        "to a full re-rendering with different synonyms, clause order and surrounding context.")
    add("")
    lex = m["lexicon_coverage"]
    add("Independence check. The generator's paraphrase layer contains %s pairs of alternative surfaces for "
        "one slot value. The engine's lexicon reduces %s of them (%s) to one canonical form. The matcher was "
        "not built from the generator's vocabulary, and the cost of that shows in section 7." % (
            "{:,}".format(lex["pairs"]), "{:,}".format(lex["reduced_to_one_form"]), _pct(lex["coverage"])))
    add("")
    add(_table(lex["by_slot"], ["slot", "pairs", "reduced_to_one_form", "coverage"],
               {"reduced_to_one_form": "reduced to one form"}))
    add("")
    add("Horizon population: %s regulatory matters in the first scan, then two further scans (%s items) in "
        "which each matter is unchanged verbatim, unchanged but re-worded, materially changed (stage, key "
        "date, amount or threshold, must against may, frequency, scope, or an added obligation) or absent, "
        "plus new matters and near-twin matters from the same authority on the same topic." % (
            "{:,}".format(pop["horizon_items_per_scan"][0]),
            " and ".join("{:,}".format(n) for n in pop["horizon_items_per_scan"][1:])))
    add("")
    add("## 3. Operating point")
    add("")
    add("Positive class: %s. A positive is detected when the engine keeps it out of every existing entry "
        "(NEW or REVIEW). A false negative is a false merge." % POSITIVE_CLASS)
    add("")
    add("| | kept separate (NEW or REVIEW) | merged (DUPLICATE or VARIANT) |")
    add("| --- | --- | --- |")
    add("| latent concept not in inventory | %s | %s |" % ("{:,}".format(c["tp"]), "{:,}".format(c["fn"])))
    add("| latent concept in inventory | %s | %s |" % ("{:,}".format(c["fp"]), "{:,}".format(c["tn"])))
    add("")
    add("Recall on the positive class %.4f. Specificity %.4f: that is the share of known red flags merged "
        "without a reviewer, and it is low by design." % (c["recall"], c["specificity"]))
    add("")
    add("Against a naive baseline (exact match on the normalized string, no quote check, no review queue):")
    add("")
    rows = [
        {"measure": "false merges", "engine": c["fn"], "baseline": b["false_merges"]},
        {"measure": "unverifiable quotes accepted", "engine": b["engine_bad_quotes_accepted"],
         "baseline": b["bad_quotes_accepted"]},
        {"measure": "known red flags merged to the right entry", "engine": b["engine_known_merged"],
         "baseline": b["known_merged"]},
        {"measure": "known red flags proposed as NEW entries", "engine": b["engine_known_to_new"],
         "baseline": b["known_proposed_new"]},
        {"measure": "known red flags routed to review", "engine": b["engine_known_to_review"],
         "baseline": b["sent_to_review"]},
    ]
    add(_table(rows, ["measure", "engine", "baseline"]))
    add("")
    add("The engine merges %s more known red flags than exact matching. Its advantage is elsewhere: it "
        "rejects every unverifiable quote the baseline would pass, and of the known red flags it does not "
        "merge it sends %s to a reviewer with a candidate entry named (the right entry in %s of cases) "
        "instead of proposing them as new entries." % (
            "{:,}".format(b["engine_known_merged"] - b["known_merged"]), "{:,}".format(s["known_to_review"]),
            _pct(s["review_suggestion_accuracy"])))
    add("")
    add("## 4. Per-category results")
    add("")
    add(_table(m["per_category"], ["category", "description", "n", "DUPLICATE", "VARIANT", "REVIEW", "NEW",
                                   "REJECTED_QUOTE"]))
    add("")
    add("Horizon mode, scans after the first, by latent fate of the item:")
    add("")
    add(_table(h["by_fate"], ["fate", "n", "UNCHANGED", "UPDATED", "REVIEW", "NEW"]))
    add("")
    add("Materially changed items by the kind of change:")
    add("")
    add(_table(h["material_by_change"], ["change", "n", "UNCHANGED", "UPDATED", "REVIEW", "NEW"]))
    add("")
    add("## 5. Threshold sweep")
    add("")
    add("Each row re-decides every proposal from the comparisons the run recorded (the strongest five "
        "recorded wordings per candidate) under a different merge rule. The deployed rule is the first row. "
        "Candidates suppressed as repeats within the intake are not proposals and are not re-decided, so a "
        "count in the first row can be lower than the operating-point count in section 3 by those candidates.")
    add("")
    sweep_cols = ["setting", "false_merges", "wrong_entry_merges", "variants_merged", "variant_merge_rate",
                  "known_to_review", "known_to_new", "novel_to_review"]
    rename = {"false_merges": "false merges", "wrong_entry_merges": "wrong-entry merges",
              "variants_merged": "variants merged", "variant_merge_rate": "variant merge rate",
              "known_to_review": "known to review", "known_to_new": "known to NEW",
              "novel_to_review": "novel to review"}
    for family, title in (("merge_rule", "Merge rule, guards removed one at a time"),
                          ("similarity_only", "Similarity score alone, no guards"),
                          ("review_threshold", "Review threshold (merge rule as deployed)")):
        add("**%s**" % title)
        add("")
        add(_table([dict(r, variant_merge_rate=_pct(r["variant_merge_rate"])) for r in m["sweep"]
                    if r["family"] == family], sweep_cols, rename))
        add("")
    deployed = m["sweep"][0]
    safe = [r for r in m["sweep"] if r["family"] != "review_threshold" and r["false_merges"] == 0
            and r["wrong_entry_merges"] == 0 and r["variants_merged"] > deployed["variants_merged"]]
    if safe:
        add("Settings that merged more variants than the deployed rule with no false merge on this "
            "population: %s. That is one population; see METHODOLOGY.md before adopting one." % "; ".join(
                r["setting"] for r in safe))
    else:
        add("No looser merge rule in the sweep merged more variants without also merging different red "
            "flags.")
    add("The review threshold moves known red flags between the review queue and NEW proposals, and moves "
        "novel candidates the other way. It does not affect merges.")
    add("")
    add("Horizon mode, alternative rules for calling a linked item UNCHANGED:")
    add("")
    add(_table(h["unchanged_rule_sweep"], ["rule", "material_reported_unchanged", "reworded_suppressed"],
               {"material_reported_unchanged": "material changes reported UNCHANGED",
                "reworded_suppressed": "re-worded items suppressed"}))
    add("")
    add("## 6. False-negative safety")
    add("")
    add(attest.bound_sentence(c["tp"], c["fn"], confidence=0.95,
                              unit="candidates whose latent concept is not in the inventory"))
    add("")
    add("Structural gates. Any failure makes the harness exit non-zero and no evidence is written.")
    add("")
    add(_table([{"gate": g["id"], "claim": g["claim"], "exposures": g["exposures"], "failures": g["failures"],
                 "95% upper bound": ("%.4f%%" % (100 * g["upper_bound_95"])) if g["upper_bound_95"] is not None else "n/a",
                 "result": "PASS" if g["passed"] else "FAIL"} for g in gates],
               ["gate", "claim", "exposures", "failures", "95% upper bound", "result"]))
    add("")
    add("The bound column is the exact one-sided 95% Clopper-Pearson upper limit on the failure rate given "
        "zero failures in that many exposures. For G5, G7, G8 and G11 the exposures are a short list of "
        "distinct checks, so the bound is wide and the claim is structural: the property holds by "
        "construction of the code path and the checks confirm it was exercised.")
    add("")
    add("Approval and log detail. First run: %s proposals. Second run of the same intake: %s. A reviewer "
        "decided all of them (%s) and the inventory moved to version %d with %s entries and %s sources added, "
        "every one traceable to a logged proposal and decision. The same intake after that approval: %s "
        "proposals. File-level check on %s candidates: inventory file SHA-256 identical across two "
        "reconciliations and an approval written to a separate file; %s log entries, chain verified." % (
            "{:,}".format(flow["proposals_first_run"]), flow["proposals_second_run"],
            ", ".join("%s %s" % ("{:,}".format(v), k) for k, v in sorted(flow["decisions"].items())),
            flow["inventory_version_after"], "{:,}".format(flow["entries_added"]),
            "{:,}".format(flow["sources_added"]), flow["proposals_after_full_approval"],
            "{:,}".format(files["candidates"]), files["log_entries"]))
    add("")
    add(_table([{"refused approval": r["attempt"], "refused, inventory unchanged": "yes" if r["refused"] else "NO"}
                for r in flow["refusals"]], ["refused approval", "refused, inventory unchanged"]))
    add("")
    add(_table([{"log tamper": t["tamper"], "detected": "yes" if t["detected"] else "NO"}
                for t in flow["tamper_checks"]], ["log tamper", "detected"]))
    add("")
    t = m["trials"]
    if t:
        add("Multi-seed stability, %d seeds (%s), same sizes:" % (t["trials"], ", ".join(str(x) for x in t["seeds"])))
        add("")
        add(_table([dict(r, variant_merge_rate=_pct(r["variant_merge_rate"]),
                         known_to_new_rate=_pct(r["known_to_new_rate"]),
                         novel_to_review_rate=_pct(r["novel_to_review_rate"])) for r in t["rows"]],
                   ["seed", "novel", "false_merges", "wrong_entry_merges", "bad_quotes_accepted",
                    "variant_merge_rate", "known_to_new_rate", "novel_to_review_rate", "horizon_material",
                    "horizon_material_unchanged", "horizon_false_links"],
                   {"false_merges": "false merges", "wrong_entry_merges": "wrong-entry merges",
                    "bad_quotes_accepted": "bad quotes accepted", "variant_merge_rate": "variant merge rate",
                    "known_to_new_rate": "known to NEW", "novel_to_review_rate": "novel to review",
                    "horizon_material": "horizon material", "horizon_material_unchanged": "reported UNCHANGED",
                    "horizon_false_links": "false links"}))
        add("")
        pooled = t["pooled"]
        if pooled["false_merge_upper_bound_95"] is not None:
            add("Pooled across seeds: %s false merges in %s novel candidates (95%% upper bound %.4f%%); %s "
                "silent changes in %s materially changed horizon items (95%% upper bound %.4f%%). Each seed is "
                "an independent draw from the same generator, so pooling tightens the bound for this "
                "generator and says nothing more about live data." % (
                    pooled["false_merges"], "{:,}".format(pooled["novel"]),
                    100 * pooled["false_merge_upper_bound_95"], pooled["horizon_material_unchanged"],
                    "{:,}".format(pooled["horizon_material"]), 100 * pooled["horizon_upper_bound_95"]))
            add("")
    else:
        add("Multi-seed stability was not run in this invocation (`--trials 0`).")
        add("")
    add("## 7. Volume funnel")
    add("")
    counts = op["counts"]
    verified = m["quote_verification"]["genuine_quotes"]
    funnel = [
        {"stage": "candidates read", "count": pop["candidates"]},
        {"stage": "quote not found verbatim: rejected", "count": counts.get(E.REJECTED, 0)},
        {"stage": "already recorded from this source: DUPLICATE, no action", "count": counts.get(E.DUPLICATE, 0)},
        {"stage": "repeated within the intake: suppressed", "count": counts.get(E.SUPPRESSED, 0)},
        {"stage": "proposed VARIANT (attach source to an existing entry)", "count": counts.get(E.VARIANT, 0)},
        {"stage": "proposed REVIEW (reviewer decides, candidate entry named)", "count": counts.get(E.REVIEW, 0)},
        {"stage": "proposed NEW (new entry)", "count": counts.get(E.NEW, 0)},
    ]
    add(_table(funnel, ["stage", "count"]))
    add("")
    add("Reviewer workload and inventory bloat, measured against the latent truth:")
    add("")
    burden = [
        {"measure": "re-extractions recognised as DUPLICATE", "count": s["duplicates_recognised"],
         "of": s["duplicates"], "share": _pct(_rate(s["duplicates_recognised"], s["duplicates"]))},
        {"measure": "true variants merged automatically", "count": s["variants_auto_merged"],
         "of": s["variants"], "share": _pct(s["variant_auto_merge_rate"])},
        {"measure": "true variants sent to REVIEW (workload)", "count": s["variants_to_review"],
         "of": s["variants"], "share": _pct(_rate(s["variants_to_review"], s["variants"]))},
        {"measure": "true variants proposed as NEW (bloat if accepted unread)", "count": s["variants_to_new"],
         "of": s["variants"], "share": _pct(_rate(s["variants_to_new"], s["variants"]))},
        {"measure": "REVIEW proposals for known flags naming the right entry", "count": s["review_suggestion_correct"],
         "of": s["review_suggestions"], "share": _pct(s["review_suggestion_accuracy"])},
        {"measure": "novel candidates sent to REVIEW (workload)", "count": s["novel_to_review"],
         "of": novel, "share": _pct(_rate(s["novel_to_review"], novel))},
        {"measure": "all REVIEW proposals, share of verified candidates", "count": s["review_queue"],
         "of": verified, "share": _pct(s["review_queue_share_of_verified"])},
    ]
    add(_table(burden, ["measure", "count", "of", "share"]))
    add("")
    add("Horizon funnel. A recurring scan should report only what changed:")
    add("")
    add(_table(h["scans"], ["scan_date", "items", "NEW", "UPDATED", "REVIEW", "UNCHANGED", "NOT_SEEN",
                            "reported_to_reader"],
               {"scan_date": "scan", "reported_to_reader": "reported to reader", "NOT_SEEN": "NOT_SEEN (carried)"}))
    add("")
    classes = h["update_classes_by_fate"]
    add("%s of %s unchanged items were carried forward silently; the other %s had been absent from the "
        "previous scan and were reported as UPDATED with class REAPPEARED. %s of %s re-worded but "
        "substantively unchanged items were reported: the engine does not decide that a re-wording is "
        "immaterial. Of %s materially changed items, %s were linked and reported UPDATED and %s could not be "
        "linked with certainty and were reported as REVIEW or NEW; %s was reported UNCHANGED, and %s was "
        "given the change class WORDING, the label for a difference confined to surface form." % (
            "{:,}".format(h["unchanged_verbatim_suppressed"]), "{:,}".format(h["unchanged_verbatim_total"]),
            "{:,}".format(classes.get("unchanged_verbatim", {}).get("REAPPEARED", 0)),
            "{:,}".format(h["reworded_reported"]), "{:,}".format(h["reworded_total"]),
            "{:,}".format(h["material"]), "{:,}".format(h["material_linked_and_reported_updated"]),
            "{:,}".format(h["material_reported_as_review_or_new"]),
            h["material_reported_unchanged"] or "none", h["material_updates_labelled_wording_only"] or "none"))
    add("")
    add("Change classes on UPDATED items, by latent fate:")
    add("")
    add(_table([{"fate": fate, "change classes": ", ".join("%s %s" % ("{:,}".format(v), k) for k, v in row.items())}
                for fate, row in classes.items()], ["fate", "change classes"]))
    add("")
    add("## 8. Limitations")
    add("")
    for line in (
        "The population is synthetic. Its sentences come from a slot grammar with a few hundred surface "
        "forms. Real advisories are longer, less regular and state one indicator across several sentences. "
        "Zero false merges here is evidence about the merge rule on this grammar, not a measured rate on "
        "real publications.",
        "The zero is bounded, not proven. The bound in section 6 is set by the number of novel candidates "
        "tested and tightens only with more of them.",
        "The merge rule is deliberately narrow. Most true variants go to a reviewer or are proposed as new "
        "entries. A team that accepts NEW proposals without reading them will grow duplicate entries at the "
        "rate shown in section 7.",
        "Canonical form depends on a hand-built lexicon (inflection rules, a synonym table, a list of "
        "scaffolding words and dropped function words). A synonym pair that is wrong for a team's domain "
        "would merge two different red flags. Every lexicon change must be re-validated on that team's own "
        "labelled pairs before use.",
        "The engine reads English text. It does not read tables, footnotes, images or other languages, and "
        "it does not extract candidates: extraction happens upstream, by a person or a model, and the engine "
        "verifies only that what was extracted is really in the source text supplied.",
        "Quote verification proves the quote is in the supplied source text. It does not prove the source "
        "text is the publication it claims to be, that the quote is the right passage, or that it is in "
        "context.",
        "The approval check establishes that a named reviewer is recorded and that the approval is bound to "
        "one run and one inventory hash. It does not authenticate that person. Identity and segregation of "
        "duties belong to the system the engine is deployed in.",
        "The hash chain detects edits to the log. It does not prevent someone with write access from "
        "replacing the whole log; retention and write protection are deployment controls.",
        "Horizon mode links items by authority and reference, then by exact text. An authority that "
        "re-issues a matter with a new reference and new wording is reported as REVIEW or NEW, not UPDATED. "
        "A change confined to a document the summary does not reflect is invisible to it.",
    ):
        add("- " + line)
    add("")
    add("## 9. Reproduction")
    add("")
    add("```bash")
    add("cd frameworks/red-flag-inventory")
    add(command)
    add("```")
    add("")
    add("The run is deterministic for a given seed and sizes: `metrics.json` is byte-identical across runs "
        "apart from the provenance fields in `manifest` (timestamp, git state, environment, wall clock). "
        "`python3 run_validation.py --negative-control` runs the same harness with a similarity-only "
        "matcher and must exit non-zero.")
    add("")
    return "\n".join(L)


def write_evidence(out_dir, metrics, report, result):
    os.makedirs(out_dir, exist_ok=True)

    def dump(name, obj):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(obj, handle, indent=2, sort_keys=True, ensure_ascii=False)
            handle.write("\n")

    dump("metrics.json", metrics)
    dump("run-manifest.json", metrics["manifest"])
    dump("proposals-sample.json", sample_proposals(result))
    with open(os.path.join(out_dir, "VALIDATION-REPORT.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(report)
    with open(os.path.join(out_dir, "confusion-matrix.csv"), "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["ground_truth", "disposition", "count"])
        for ground in ("novel", "known_duplicate", "known_variant", "unverifiable_quote"):
            for cls in CLASSES:
                writer.writerow([ground, cls, result["scored"]["cells"].get((ground, cls), 0)])
    with open(os.path.join(out_dir, "threshold-sweep.csv"), "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        columns = ["family", "setting", "false_merges", "wrong_entry_merges", "variants_merged",
                   "variant_merge_rate", "known_to_review", "known_to_new", "novel_to_review", "novel_to_new",
                   "horizon_material_reported_unchanged", "horizon_reworded_suppressed"]
        writer.writerow(columns)
        for row in metrics["sweep"]:
            writer.writerow([row.get(c, "") for c in columns])
        for row in metrics["horizon"]["unchanged_rule_sweep"]:
            writer.writerow(["horizon_unchanged_rule", row["rule"]] + [""] * 8
                            + [row["material_reported_unchanged"], row["reworded_suppressed"]])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate the red-flag inventory engine against a latent truth")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--entries", type=int, default=600, help="red flags already in the inventory")
    ap.add_argument("--candidates", type=int, default=3600, help="candidates in the intake")
    ap.add_argument("--matters", type=int, default=800, help="regulatory matters in the first horizon scan")
    ap.add_argument("--trials", type=int, default=0, help="seeds for the multi-seed stability check")
    ap.add_argument("--out", default=os.path.join(HERE, "evidence"))
    ap.add_argument("--no-write", action="store_true", help="run every gate, write nothing")
    ap.add_argument("--negative-control", action="store_true",
                    help="run with a deliberately loosened matcher; the harness must exit non-zero")
    args = ap.parse_args(argv)
    if min(args.entries, args.candidates, args.matters) < 1 or args.trials < 0:
        ap.error("sizes must be positive and --trials non-negative")
    config = LOOSENED if args.negative_control else E.DEFAULT_CONFIG

    result = evaluate(args.seed, args, config)
    gates = build_gates(result)
    trials = run_trials(result, args, config) if args.trials else None
    if trials is not None:
        gate(gates, "G12", "Multi-seed: G1-G4, G9, G10 and horizon conservation hold on every seed",
             trials["trials"], trials["gate_breaches"])
    s = result["scored"]
    print("red-flag inventory — seed %d, %d entries, %d candidates, %d matters%s" % (
        args.seed, args.entries, args.candidates, args.matters,
        "  [NEGATIVE CONTROL: loosened matcher]" if args.negative_control else ""))
    print("  classification: %s" % json.dumps(result["run"]["counts"], sort_keys=True))
    print("  novel %d -> false merges %d | known %d -> merged %d, review %d, new %d | bad quotes %d -> accepted %d" % (
        s["novel"], s["false_merges"], s["known"], s["known_merged_correct"], s["known_to_review"],
        s["known_to_new"], s["bad_quotes"], s["bad_quotes_accepted"]))
    for g in gates:
        print("  %-4s %s  %d failures / %d exposures  %s" % (
            g["id"], "PASS" if g["passed"] else "FAIL", g["failures"], g["exposures"], g["claim"]))
    failed = [g["id"] for g in gates if not g["passed"]]
    if failed:
        print("\nGATE BREACH: %s — no evidence written" % ", ".join(failed))
        return 1
    manifest = {
        "framework": FRAMEWORK, "seed": args.seed, "entries": args.entries, "candidates": args.candidates,
        "matters": args.matters, "horizon_scans": len(result["population"]["horizon_scans"]["scans"]),
        "trials": args.trials, "records": args.candidates, "matcher_config": asdict(config),
        "negative_control": args.negative_control,
        "inventory_sha256": result["run"]["inventory_sha256"], "intake_sha256": result["run"]["intake_sha256"],
        "source_sha256": attest.file_hashes(
            [os.path.join(HERE, name) for name in ("engine.py", "generate_synthetic_data.py", "run_validation.py")],
            HERE),
    }
    attest.enrich_manifest(manifest, _T0)
    metrics = build_metrics(result, gates, trials, manifest, config)
    command = "python3 run_validation.py --seed %d --entries %d --candidates %d --matters %d" % (
        args.seed, args.entries, args.candidates, args.matters)
    if args.trials:
        command += " --trials %d" % args.trials

    if args.no_write or args.negative_control:
        print("\nall gates PASSED (nothing written)")
        return 0
    write_evidence(args.out, metrics, render_report(metrics, command), result)
    print("\nevidence written -> %s/  (all gates PASSED, %.2fs)" % (
        os.path.relpath(args.out), manifest["wall_clock_seconds"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
