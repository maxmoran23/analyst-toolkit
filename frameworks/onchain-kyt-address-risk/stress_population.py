"""
Latent-truth stress population for on-chain KYT address-risk validation.

The constructed population in `generate_synthetic_data.py` builds each group of
addresses around a disposition outcome, so it tests that the engine implements its
rules as written. This module is the independent counterpart. It simulates what
actually happened to each address first, derives ground truth from that latent
record alone, and only then produces what an attribution layer would report about
it, with error.

This module does not import the disposition engine and knows none of its constants.
Category names are the shared vocabulary of the analytics taxonomy; nothing else is
shared. Severities, hop decay, and every disposition threshold live on the other
side of the boundary, in the harness and the engine.

Latent flow model (one record per screened address)
---------------------------------------------------
  source entity     one source, with a TRUE category (serious illicit, grey, benign)
  relay wallets     0-3 wallets the source entity itself controls and forwards
                    through; funded only by the entity, so they pass value 1:1
  transfers         1-6 transfers from the moment value leaves the entity's control
                    until it reaches the address; each carries the share of the
                    receiving wallet's inflow that came down this path
                    (proportional accounting: the rest of that wallet's inflow is
                    unrelated value)
  commingling       on paths of 2+ transfers, an intermediary may be a commingling
  service           service (an omnibus pool); value leaving it is not attributable
                    to any one depositor

Ground truth (latent facts only)
--------------------------------
  true distance     the number of transfers after value leaves the entity's control
  true illicit      the product of the per-transfer inflow shares when the source is
  value share       a serious illicit category and no commingling service sits on
                    the path; otherwise 0
  truly tainted     true illicit value share >= MATERIAL_SHARE and true distance
                    <= PROXIMATE_HOPS

The materiality definition is a stated choice, not a regulatory constant. It names
the class nobody would argue is non-actionable: at least a quarter of the address's
inflow is attributable proceeds of a serious illicit source, at most three transfers
away, with no commingling service in between. Latent taint below that line is not
in the positive class; it is reported by stratum so a reader can see what the
definition excludes.

Attribution layer (observation errors, drawn independently of the truth class)
------------------------------------------------------------------------------
  unlabelled_intermediary    the entity's relay wallets are not attributed to its
                             cluster, so they appear as extra anonymous hops: the
                             observed distance is too long
  category_mislabel          the source cluster carries the wrong category label
                             (or no label at all)
  commingling_flag_missing   a real commingling service on the path is not flagged
  commingling_flag_spurious  an ordinary intermediary is flagged as a commingling
                             service
  value_share_noise          ordinary estimation noise on the traced value share;
                             present on every address the layer did not partially
                             trace
  value_share_partial_trace  the trace captures only a fraction of the value that
                             actually moved, so the share is grossly under-stated
  distance_unpublished       the source feed carries no numeric hop distance

The error rates below are stated assumptions chosen to exercise each failure mode.
They are not measured vendor error rates, so recall on this population is a
sensitivity result conditional on them, not an estimate of live recall.

Each latent record keeps the parameters of every error injected into it, so
`attribution_view` can rebuild the view with all, none, or any subset of the errors
applied. The harness uses that to score every address on its error-free view and to
attribute each miss to the error that caused it.

Deterministic: draws use only `random.Random` uniform primitives and IEEE
multiplication, so the same seed yields the same population on any platform.
"""
from __future__ import annotations

import argparse
import random

# --- taxonomy vocabulary (names only; severities live with the engine) ---------
SERIOUS = ("sanctioned_address", "terrorism_financing", "ransomware", "darknet_market",
           "mixer", "stolen_funds", "fraud_proceeds", "scam")
GREY = ("high_risk_exchange", "gambling", "unhosted_wallet")
BENIGN = ("licensed_exchange", "defi_bluechip", "merchant_processor", "mining_pool")
UNLABELLED = "none"

# --- materiality definition of the positive class (latent facts only) ----------
MATERIAL_SHARE = 0.25    # minimum true illicit value share of the address's inflow
PROXIMATE_HOPS = 3       # maximum true transfers from the source entity

# Reporting band for latent taint below the materiality line.
MODERATE_SHARE = 0.10

# --- latent-world parameters ----------------------------------------------------
TRACE_HORIZON = 6        # longest path the analytics layer follows (transfers)
SOURCE_CLASS_WEIGHTS = (("serious", 0.38), ("grey", 0.14), ("benign", 0.48))
TRANSFER_COUNT_WEIGHTS = ((1, 0.20), (2, 0.22), (3, 0.20), (4, 0.16), (5, 0.12), (6, 0.10))
RELAY_WALLET_WEIGHTS = ((0, 0.55), (1, 0.25), (2, 0.14), (3, 0.06))
DOMINANT_INFLOW_PROB = 0.55                  # the path supplies most of the wallet's inflow
DOMINANT_INFLOW_RANGE = (0.60, 1.00)
MINOR_INFLOW_BANDS = (((0.003, 0.03), 0.30), ((0.03, 0.10), 0.30),
                      ((0.10, 0.30), 0.25), ((0.30, 0.60), 0.15))
COMMINGLING_SERVICE_PROB = 0.30              # given a path of 2+ transfers

# --- attribution-layer error rates (assumptions, not measurements) --------------
P_RELAYS_UNLABELLED = 0.30                   # given the path has relay wallets
P_CATEGORY_MISLABEL = 0.06
P_COMMINGLING_FLAG_MISSING = 0.10            # given a real service on the path
P_COMMINGLING_FLAG_SPURIOUS = 0.03           # given 2+ transfers and no real service
P_PARTIAL_TRACE = 0.08
ORDINARY_SHARE_NOISE = (0.75, 1.25)          # multiplicative, every address
PARTIAL_TRACE_FACTOR = (0.05, 0.60)          # multiplicative, when the trace is partial
P_DISTANCE_UNPUBLISHED = 0.10

# What a wrong label turns into, by the true class of the source.
MISLABEL_TARGETS = {
    "serious": (("benign", 0.35), ("unlabelled", 0.15), ("grey", 0.25), ("serious", 0.25)),
    "grey": (("benign", 0.50), ("serious", 0.25), ("grey", 0.25)),
    "benign": (("grey", 0.50), ("serious", 0.20), ("benign", 0.30)),
}
_CLASS_MEMBERS = {"serious": SERIOUS, "grey": GREY, "benign": BENIGN}

ERROR_TYPES = ("unlabelled_intermediary", "category_mislabel", "commingling_flag_missing",
               "commingling_flag_spurious", "value_share_noise",
               "value_share_partial_trace", "distance_unpublished")
_SHARE_ERRORS = ("value_share_noise", "value_share_partial_trace")

# Latent strata, in reporting order. Every record falls in exactly one.
STRATA = ("truly_tainted", "material_distant", "moderate_proximate", "weak_trace",
          "commingled", "grey_source", "benign_source")
STRATUM_MEANING = {
    "truly_tainted": f"serious source, no commingling service, true share >= "
                     f"{MATERIAL_SHARE:.0%}, true distance <= {PROXIMATE_HOPS}",
    "material_distant": f"serious source, no commingling service, true share >= "
                        f"{MATERIAL_SHARE:.0%}, true distance > {PROXIMATE_HOPS}",
    "moderate_proximate": f"serious source, no commingling service, true share "
                          f"{MODERATE_SHARE:.0%} to {MATERIAL_SHARE:.0%}, true distance "
                          f"<= {PROXIMATE_HOPS}",
    "weak_trace": "serious source, no commingling service, all remaining share and "
                  "distance combinations",
    "commingled": "serious source, commingling service on the true path",
    "grey_source": "source is a grey category (not in the positive class)",
    "benign_source": "source is a benign category",
}


def _weighted(rng, table):
    """Pick a value from ((value, weight), ...) with one uniform draw."""
    u = rng.random()
    acc = 0.0
    for value, weight in table:
        acc += weight
        if u < acc:
            return value
    return table[-1][0]


def _inflow_share(rng):
    if rng.random() < DOMINANT_INFLOW_PROB:
        return rng.uniform(*DOMINANT_INFLOW_RANGE)
    return rng.uniform(*_weighted(rng, MINOR_INFLOW_BANDS))


def _product(values):
    out = 1.0
    for v in values:
        out *= v
    return out


def _stratum(source_class, commingled, share, hops):
    if source_class == "grey":
        return "grey_source"
    if source_class == "benign":
        return "benign_source"
    if commingled:
        return "commingled"
    if share >= MATERIAL_SHARE:
        return "truly_tainted" if hops <= PROXIMATE_HOPS else "material_distant"
    if share >= MODERATE_SHARE and hops <= PROXIMATE_HOPS:
        return "moderate_proximate"
    return "weak_trace"


def _latent_record(rng):
    """Simulate what actually happened to one address. No observation error yet."""
    address = "0x%012x" % rng.randrange(16 ** 12)
    direction = rng.choice(("inbound", "outbound"))
    source_class = _weighted(rng, SOURCE_CLASS_WEIGHTS)
    category = rng.choice(_CLASS_MEMBERS[source_class])
    transfers = _weighted(rng, TRANSFER_COUNT_WEIGHTS)
    relays = min(_weighted(rng, RELAY_WALLET_WEIGHTS), TRACE_HORIZON - transfers)
    shares = [_inflow_share(rng) for _ in range(transfers)]
    service_index = None
    if transfers >= 2 and rng.random() < COMMINGLING_SERVICE_PROB:
        service_index = rng.randint(1, transfers - 1)
    traced_share = _product(shares)
    attributable = source_class == "serious" and service_index is None
    illicit_share = traced_share if attributable else 0.0
    stratum = _stratum(source_class, service_index is not None, traced_share, transfers)
    return {
        "address_id": address, "direction": direction,
        "source_class": source_class, "source_category": category,
        "relay_wallets": relays, "hop_shares": shares, "service_index": service_index,
        "true_hops": transfers, "true_illicit_share": illicit_share,
        "truly_tainted": stratum == "truly_tainted", "stratum": stratum,
    }


def _wrong_label(rng, source_class, true_category):
    target_class = _weighted(rng, MISLABEL_TARGETS[source_class])
    if target_class == "unlabelled":
        return UNLABELLED
    choices = [c for c in _CLASS_MEMBERS[target_class] if c != true_category]
    return rng.choice(choices)


def _draw_errors(rng, record):
    """Draw the attribution errors for one record. Conditions are structural (is
    there a relay, a service, an intermediary to mis-flag), never the truth label."""
    errors = {}
    if record["relay_wallets"] and rng.random() < P_RELAYS_UNLABELLED:
        errors["unlabelled_intermediary"] = record["relay_wallets"]
    if rng.random() < P_CATEGORY_MISLABEL:
        errors["category_mislabel"] = _wrong_label(
            rng, record["source_class"], record["source_category"])
    if record["service_index"] is not None:
        if rng.random() < P_COMMINGLING_FLAG_MISSING:
            errors["commingling_flag_missing"] = True
    elif record["true_hops"] >= 2 and rng.random() < P_COMMINGLING_FLAG_SPURIOUS:
        errors["commingling_flag_spurious"] = rng.randint(1, record["true_hops"] - 1)
    if rng.random() < P_PARTIAL_TRACE:
        errors["value_share_partial_trace"] = rng.uniform(*PARTIAL_TRACE_FACTOR)
    else:
        errors["value_share_noise"] = rng.uniform(*ORDINARY_SHARE_NOISE)
    if rng.random() < P_DISTANCE_UNPUBLISHED:
        errors["distance_unpublished"] = True
    return errors


def make_population(n, rng):
    """n latent records, each carrying its truth and its injected-error parameters.

    The latent world and the attribution errors draw from two separate streams, so
    changing an assumed error rate changes what is observed about the addresses and
    never which addresses exist or which of them are tainted."""
    world = random.Random(rng.getrandbits(64))
    attribution = random.Random(rng.getrandbits(64))
    rows = []
    for _ in range(n):
        record = _latent_record(world)
        record["errors"] = _draw_errors(attribution, record)
        rows.append(record)
    return rows


def attribution_view(record, errors=None):
    """What the attribution layer reports about one address.

    `errors` selects which of the record's injected errors are applied: None applies
    all of them (the observed view), an empty collection applies none (the
    error-free view), and any other subset gives a counterfactual view.

    Returns the path as the analytics layer sees it: the source label, the inflow
    share on each observed hop from the labelled source to the address, the index of
    the intermediary flagged as a commingling service (1-based along the path, or
    None), and whether a numeric distance is published.
    """
    injected = record["errors"]
    active = injected if errors is None else {k: injected[k] for k in errors}
    shares = list(record["hop_shares"])
    breaker = record["service_index"]
    category = record["source_category"]
    if "commingling_flag_missing" in active:
        breaker = None
    if "commingling_flag_spurious" in active:
        breaker = active["commingling_flag_spurious"]
    for name in _SHARE_ERRORS:
        if name in active:
            shares[-1] = min(1.0, shares[-1] * active[name])
    if "unlabelled_intermediary" in active:
        extra = active["unlabelled_intermediary"]
        shares = [1.0] * extra + shares
        if breaker is not None:
            breaker += extra
    if "category_mislabel" in active:
        category = active["category_mislabel"]
    return {"category": category, "shares": shares, "breaker_index": breaker,
            "distance_published": "distance_unpublished" not in active,
            "direction": record["direction"]}


def describe():
    """The definition and the assumed rates, for the harness to print. Keeps every
    figure in the emitted report traceable to a constant in this file."""
    return {
        "material_share": MATERIAL_SHARE,
        "proximate_hops": PROXIMATE_HOPS,
        "moderate_share": MODERATE_SHARE,
        "trace_horizon": TRACE_HORIZON,
        "max_relay_wallets": max(count for count, _ in RELAY_WALLET_WEIGHTS),
        "serious_categories": list(SERIOUS),
        "source_class_weights": dict(SOURCE_CLASS_WEIGHTS),
        "commingling_service_prob": COMMINGLING_SERVICE_PROB,
        "assumed_error_rates": {
            "unlabelled_intermediary_given_relays": P_RELAYS_UNLABELLED,
            "category_mislabel": P_CATEGORY_MISLABEL,
            "commingling_flag_missing_given_service": P_COMMINGLING_FLAG_MISSING,
            "commingling_flag_spurious_given_eligible": P_COMMINGLING_FLAG_SPURIOUS,
            "partial_trace": P_PARTIAL_TRACE,
            "distance_unpublished": P_DISTANCE_UNPUBLISHED,
        },
        "ordinary_share_noise": list(ORDINARY_SHARE_NOISE),
        "partial_trace_factor": list(PARTIAL_TRACE_FACTOR),
    }


def main():
    ap = argparse.ArgumentParser(description="Print the latent composition of a stress "
                                             "population (no scoring).")
    ap.add_argument("--addresses", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rows = make_population(args.addresses, random.Random(args.seed))
    print(f"stress population: {len(rows):,} addresses  [seed={args.seed}]")
    for name in STRATA:
        print(f"  {name:<20} {sum(1 for r in rows if r['stratum'] == name):>7,}")
    for name in ERROR_TYPES:
        print(f"  error {name:<26} {sum(1 for r in rows if name in r['errors']):>7,}")


if __name__ == "__main__":
    main()
