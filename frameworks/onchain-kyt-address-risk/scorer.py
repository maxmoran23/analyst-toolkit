"""
On-chain KYT address-risk scoring engine — reference implementation.

Consumes the exposure features of a blockchain address (its strongest tainted-path
connection to an illicit entity, as a chain-analytics layer would compute via
`_lib/graph`) and dispositions it with a NAMED rationale. Full methodology in
METHODOLOGY.md; this file is its executable form.

A KYT flag is a false positive (or low-risk) several provable ways, and the engine
names which:
  benign_category      the "exposure" is to a licensed exchange / blue-chip DeFi /
                       merchant — not illicit at all
  broken_intermediary  illicit funds reach the address only THROUGH a commingling
                       service (CEX); attribution is broken downstream
  de_minimis           the traceable value share is below materiality
  diluted_distant      the illicit source is too many hops away / the exposure has
                       decayed below an actionable level

Every disposition also carries a stable machine-readable `cause` code (CAUSES below),
so an audit trail can count and sample decisions by cause without parsing prose.

What the named causes are for: they say WHY an address was cleared or kept. They are
not an accuracy improvement over a single exposure cutoff at the dilution floor, and
the evidence pack measures that head-to-head (METHODOLOGY.md section 3c).

Design posture (same conservative stance as the other frameworks):
  * Auto-clears only on a named, provable cause; never on a low score alone.
  * Never auto-clears material, proximate, unbroken exposure to a serious illicit
    category -> false-negative safety is structural.
  * Escalates such exposure for investigation / a SAR or freeze decision; it does
    not itself freeze funds or file.

Deterministic. Same inputs -> same disposition.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _lib.validation import validate_numeric_fields, validate_range
from _lib.aggregations import clamp  # noqa: E402

# Illicit-category severities (0..1). Benign categories are 0 — exposure to them is
# not risk. Illustrative; configure against your chain-analytics taxonomy.
CATEGORY_SEVERITY = {
    "sanctioned_address": 1.00, "terrorism_financing": 1.00, "ransomware": 0.95,
    "darknet_market": 0.95, "mixer": 0.92, "stolen_funds": 0.88, "fraud_proceeds": 0.80,
    "scam": 0.78, "high_risk_exchange": 0.60, "gambling": 0.40, "unhosted_wallet": 0.30,
    # benign — exposure to these is not illicit
    "licensed_exchange": 0.0, "defi_bluechip": 0.0, "merchant_processor": 0.0,
    "mining_pool": 0.0, "none": 0.0,
}


# Stable cause codes, in firing order. The first three and `diluted_distant` clear;
# the rest keep the address open.
CAUSES = ("benign_category", "broken_intermediary", "de_minimis",
          "distance_not_published", "diluted_distant", "material_exposure",
          "residual_exposure")


@dataclass
class Config:
    deminimis_fraction: float = 0.02     # value share below which exposure is immaterial
    max_actionable_hops: int = 4         # beyond this the trail is too remote
    dilution_floor: float = 0.04         # exposure below this is too decayed to action
    escalate_floor: float = 0.30         # exposure at/above which to escalate
    review_high: float = 0.12
    review_medium: float = 0.05


@dataclass
class AddressAlert:
    address: str
    top_category: str            # illicit (or benign) category of the strongest exposure
    exposure: float              # propagated taint risk in [0,1] (from _lib/graph)
    hops: object = None          # int hops to the seed, or None if unexposed
    amount_fraction: float = 0.0  # value share traceable to the source, [0,1]
    via_breaker: bool = False    # reachable from illicit funds only through a CEX
    direction: str = "inbound"   # inbound (received from) / outbound (sent to)


@dataclass
class Disposition:
    decision: str
    priority: str
    risk: float
    reason: str
    components: dict
    cause: str = ""          # one of CAUSES

    def as_row(self) -> dict:
        return {"decision": self.decision, "priority": self.priority,
                "risk": round(self.risk, 4), "cause": self.cause, "reason": self.reason}


def score_address(a: AddressAlert, config: Config = Config()) -> Disposition:
    validate_numeric_fields(a, config)
    validate_range(a.exposure, "exposure", 0, 1)
    validate_range(a.amount_fraction, "amount_fraction", 0, 1)
    if a.hops is not None and (type(a.hops) is not int or a.hops < 0):
        raise ValueError("hops must be a nonnegative integer or None")
    if config.max_actionable_hops < 0:
        raise ValueError("max_actionable_hops must be nonnegative")
    for name in ("deminimis_fraction", "dilution_floor", "escalate_floor", "review_high", "review_medium"):
        validate_range(getattr(config, name), name, 0, 1)
    sev = CATEGORY_SEVERITY.get(a.top_category, 0.30)
    risk = clamp(a.exposure)  # exposure already encodes severity x decay^hops x fraction
    components = {
        "top_category": a.top_category, "category_severity": sev,
        "exposure": round(a.exposure, 4), "hops": a.hops,
        "amount_fraction": round(a.amount_fraction, 4), "via_breaker": a.via_breaker,
        "direction": a.direction,
    }

    # ---- named clear causes first; risk only ranks what survives ----
    if sev <= 0.0:
        return Disposition("AUTO_CLEAR", "", risk,
                           f"Exposure is to a benign category ({a.top_category}); not "
                           "illicit.", components, "benign_category")
    if a.via_breaker:
        return Disposition("AUTO_CLEAR", "", risk,
                           "Illicit funds reach the address only through a commingling "
                           "service; attribution is broken downstream.", components,
                           "broken_intermediary")
    if a.amount_fraction < config.deminimis_fraction:
        return Disposition("AUTO_CLEAR", "", risk,
                           f"De-minimis traceable value ({a.amount_fraction:.1%} of "
                           "volume); below materiality.", components, "de_minimis")
    # Absent distance is NOT proven remoteness. Reaching this line means the exposure is to
    # an illicit category, is material, and is not broken by an intermediary — so a null
    # `hops` here can only mean the source did not publish a distance, never that no path
    # exists (an unexposed address is already cleared by the severity guard above).
    #
    # This matters at the integration boundary rather than in this package's own population:
    # vendor exposure material commonly carries only a binary direct/indirect flag with no
    # numeric depth, so a bridge mapping such a file would set hops=None on every indirect
    # exposure. Clearing on that would auto-clear real exposure through a harness that
    # advertises a false-negative safety gate. The de-remoteness clear cause requires a
    # distance; without one the alert stays open.
    if a.hops is None:
        return Disposition("ANALYST_REVIEW", "MEDIUM", risk,
                           f"Exposure to {a.top_category} is material and unbroken, but the "
                           "source data model does not publish hop distance — remoteness "
                           "cannot be proven, so the de-remoteness clear cause is "
                           "unavailable. Manual review.", components,
                           "distance_not_published")
    if a.hops > config.max_actionable_hops or a.exposure < config.dilution_floor:
        return Disposition("AUTO_CLEAR", "", risk,
                           f"Illicit source too remote ({a.hops} hops, exposure "
                           f"{a.exposure:.3f}); exposure decayed below an actionable level.",
                           components, "diluted_distant")

    # material, proximate, unbroken exposure -> keep open
    if a.exposure >= config.escalate_floor:
        return Disposition("ESCALATE", "", risk,
                           f"Material {a.direction} exposure to {a.top_category} "
                           f"({a.hops} hops, {a.amount_fraction:.0%} of volume); route for "
                           "investigation / SAR or freeze decision.", components,
                           "material_exposure")
    if risk >= config.review_high:
        prio = "HIGH"
    elif risk >= config.review_medium:
        prio = "MEDIUM"
    else:
        prio = "LOW"
    return Disposition("ANALYST_REVIEW", prio, risk,
                       f"Exposure to {a.top_category} ({a.hops} hops) below the "
                       "escalation level but not clearable — manual review.", components,
                       "residual_exposure")


if __name__ == "__main__":
    import json
    from _lib.graph import address_exposure
    # demonstrate composing the graph layer with the disposition engine
    edges = [("SEED", "n1", 0.9), ("n1", "TGT", 0.9)]            # 2-hop from a mixer
    ex = address_exposure(edges, {"SEED": CATEGORY_SEVERITY["mixer"]}, "TGT")
    alert = AddressAlert("0xTGT", "mixer", ex["exposure"], ex["hops"],
                         amount_fraction=0.81, via_breaker=ex["via_breaker"])
    print(json.dumps(score_address(alert).as_row(), indent=2))
