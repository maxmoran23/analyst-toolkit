"""
Source-of-funds corroboration engine.

A customer declares where their digital-asset funds came from and lists the wallets
they control. This engine tests each declared source against on-chain evidence
facts for those wallets and reports, claim by claim, how well the evidence supports
it. It sorts declarations for a human reviewer and writes the basis. It never
approves or rejects a customer.

Outputs per declaration
    claims           one tier per claim (CORROBORATED, PARTIALLY_CORROBORATED,
                     UNCORROBORATED, CONTRADICTED) with machine-readable reasons
    coverage_ratio   share of declared funds matched to consistent attributed inflow
    wallet_control   VERIFIED / ATTESTED / UNVERIFIED per wallet
    hard_risk        NONE / ELEVATED / SEVERE / UNKNOWN overlay
    route            STANDARD_REVIEW, REQUEST_INFORMATION or ESCALATE

Error posture. The costly error is a declaration the evidence contradicts or fails
to support reaching STANDARD_REVIEW, the lowest-scrutiny route. STANDARD_REVIEW is
therefore a conjunction: every wallet has evidence and a control proof, hard-risk
screening is complete and clean, nothing is contradicted, and every claim is
CORROBORATED. Missing or unknown evidence fails the conjunction, so it routes to
REQUEST_INFORMATION and never to STANDARD_REVIEW. Invalid inputs raise ValueError;
nothing is clipped, defaulted or guessed.

What the engine cannot see. It reads attribution labels, dates, amounts and proof
types. A fabricated declaration written to match all of those is indistinguishable
from a truthful one here. See METHODOLOGY.md section 4.

Pure standard library. Full specification: METHODOLOGY.md.
"""
from __future__ import annotations

import csv
import datetime
import math
import os
import sys
from dataclasses import dataclass
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _lib.validation import canonical_choice, validate_numeric_fields, validate_range  # noqa: E402

# --- registered taxonomies. An unregistered value raises; there is no fallback. ----
CUSTOMER_TYPES = ("individual", "early_adopter_or_miner", "fund",
                  "corporate_treasury", "vasp_or_otc_desk")
SOURCE_CATEGORIES = ("employment_income_via_exchange", "business_proceeds",
                     "mining_or_validator_rewards", "token_allocation_or_vesting",
                     "trading_gains", "inheritance_or_gift", "defi_yield",
                     "asset_sale", "investor_capital")
UNATTRIBUTED = "unattributed"
COUNTERPARTY_CATEGORIES = ("exchange", "otc_desk", "mining_pool", "staking_validator",
                           "token_issuer", "defi_protocol", "payment_processor",
                           "private_wallet", UNATTRIBUTED)
HARD_RISK_CATEGORIES = ("sanctioned", "mixer", "darknet", "scam")
CONTROL_PROOFS = ("signed_message", "test_transfer", "exchange_statement", "none")

TIERS = ("CORROBORATED", "PARTIALLY_CORROBORATED", "UNCORROBORATED", "CONTRADICTED")
ROUTES = ("STANDARD_REVIEW", "REQUEST_INFORMATION", "ESCALATE")
LOWEST_SCRUTINY_ROUTE = "STANDARD_REVIEW"

# --- expectation table: attributed counterparties that corroborate each source -----
EXPECTED_COUNTERPARTIES = {
    "employment_income_via_exchange": frozenset({"exchange"}),
    "business_proceeds": frozenset({"payment_processor", "exchange", "otc_desk"}),
    "mining_or_validator_rewards": frozenset({"mining_pool", "staking_validator"}),
    "token_allocation_or_vesting": frozenset({"token_issuer"}),
    "trading_gains": frozenset({"exchange", "defi_protocol", "otc_desk"}),
    "inheritance_or_gift": frozenset({"private_wallet"}),
    "defi_yield": frozenset({"defi_protocol", "staking_validator"}),
    "asset_sale": frozenset({"exchange", "otc_desk"}),
    "investor_capital": frozenset({"exchange", "otc_desk", "private_wallet"}),
}
# On-chain inflow cannot establish these on its own. Without a supporting document a
# fully matched claim is capped at PARTIALLY_CORROBORATED. The engine records that a
# document was supplied; it does not read or verify the document.
DOCUMENT_DEPENDENT_SOURCES = frozenset({"inheritance_or_gift", "asset_sale", "investor_capital"})
DOCUMENT_DEPENDENT_CUSTOMER_TYPES = frozenset({"vasp_or_otc_desk"})   # commingled client flow
ATYPICAL_SOURCES = {
    "individual": frozenset({"investor_capital"}),
    "early_adopter_or_miner": frozenset({"investor_capital"}),
    "fund": frozenset({"employment_income_via_exchange", "inheritance_or_gift"}),
    "corporate_treasury": frozenset({"employment_income_via_exchange", "inheritance_or_gift"}),
    "vasp_or_otc_desk": frozenset({"employment_income_via_exchange", "inheritance_or_gift"}),
}
CONTROL_STATUS = {"signed_message": "VERIFIED", "test_transfer": "VERIFIED",
                  "exchange_statement": "ATTESTED", "none": "UNVERIFIED"}

_COUNTERPARTY_SET = frozenset(COUNTERPARTY_CATEGORIES)

MIN_YEAR, MAX_YEAR = 2009, 2100
MAX_AMOUNT_USD = 1e15

REASONS = {
    # claim level
    "SUPPORT_MEETS_CORROBORATION_FLOOR": "consistent attributed inflow in the stated period covers the claim",
    "SUPPORT_PARTIAL": "consistent attributed inflow covers part of the claim",
    "SUPPORT_BELOW_PARTIAL_FLOOR": "consistent attributed inflow covers little of the claim",
    "NO_CONSISTENT_INFLOW_IN_PERIOD": "no inflow from an expected counterparty in the stated period",
    "UNATTRIBUTED_INFLOW_COULD_EXPLAIN_GAP": "unattributed inflow in the period is at least as large as the shortfall",
    "CONSISTENT_INFLOW_IN_UNVERIFIED_WALLET": "an expected counterparty paid a wallet with no control proof",
    "EVIDENCE_UNAVAILABLE_FOR_A_WALLET": "at least one declared wallet has no evidence export",
    "DOCUMENT_REQUIRED_NOT_SUPPLIED": "this source or customer type needs a document on-chain inflow cannot replace",
    "SOURCE_ATYPICAL_FOR_CUSTOMER_TYPE": "this source is not expected for this customer type",
    "TIMELINE_PRECEDES_WALLET_HISTORY": "the stated period ends before any declared wallet first received value",
    "CLAIM_EXCEEDS_TOTAL_OBSERVED_INFLOW": "the claimed amount exceeds everything the declared wallets received",
    "ATTRIBUTED_INFLOW_SHOWS_DIFFERENT_SOURCE": "well-attributed wallets show funds of this size arriving from other counterparty types",
    # route level
    "ALL_CLAIMS_CORROBORATED": "every claim is corroborated and every structural check is clean",
    "CONTROL_ATTESTED_NOT_CRYPTOGRAPHIC": "at least one wallet is evidenced by a statement, not a signature or test transfer",
    "NO_WALLETS_DECLARED": "no wallet was declared, so nothing can be tested",
    "WALLET_CONTROL_UNVERIFIED": "at least one declared wallet has no control proof",
    "WALLET_EVIDENCE_UNAVAILABLE": "at least one declared wallet has no evidence export",
    "HARD_RISK_SCREENING_UNAVAILABLE": "hard-risk exposure is unknown for at least one wallet",
    "HARD_RISK_ELEVATED": "hard-risk exposure above the de minimis share",
    "HARD_RISK_SEVERE": "hard-risk exposure at or above a severe threshold",
    "CLAIM_NOT_FULLY_CORROBORATED": "at least one claim is partially corroborated or uncorroborated",
    "CLAIM_CONTRADICTED": "at least one claim is contradicted by the evidence",
    "DECLARED_TOTAL_EXCEEDS_OBSERVED_INFLOW": "the declared total exceeds everything the declared wallets received",
}


# ------------------------------------------------------------------ input contract

@dataclass(frozen=True)
class SourceClaim:
    claim_id: str
    category: str                 # one of SOURCE_CATEGORIES
    claimed_amount_usd: float     # value the customer says reached the declared wallets
    period_start_year: int        # first calendar year the source funded the wallets
    period_end_year: int          # last calendar year, inclusive
    document_supplied: bool       # recorded, not verified


class InflowFact(NamedTuple):
    year: int
    counterparty_category: str    # one of COUNTERPARTY_CATEGORIES
    amount_usd: float


@dataclass(frozen=True)
class WalletEvidence:
    wallet_id: str
    control_proof: str                       # one of CONTROL_PROOFS
    evidence_available: bool                 # False: no export exists for this wallet
    first_seen_date: str | None = None       # ISO date of the first inbound value
    inflows: tuple = ()                      # InflowFact rows
    exposure_sanctioned: float | None = None   # share of inflow value, direct and indirect;
    exposure_mixer: float | None = None        # None means not screened
    exposure_darknet: float | None = None
    exposure_scam: float | None = None


@dataclass(frozen=True)
class Declaration:
    customer_id: str
    customer_type: str            # one of CUSTOMER_TYPES
    claims: tuple                 # SourceClaim rows, at least one
    wallets: tuple                # WalletEvidence rows; empty is valid and routes to a human


@dataclass(frozen=True)
class Config:
    corroboration_floor: float = 0.80
    partial_floor: float = 0.40
    period_grace_years: int = 1
    amount_contradiction_multiple: float = 1.50
    different_source_support_ceiling: float = 0.20
    different_source_attributed_share: float = 0.75
    different_source_leftover_multiple: float = 0.50
    hard_risk_de_minimis_share: float = 0.005
    hard_risk_severe_sanctioned: float = 0.01
    hard_risk_severe_darknet: float = 0.05
    hard_risk_severe_mixer: float = 0.10
    hard_risk_severe_scam: float = 0.10


# ----------------------------------------------------------------- output contract

@dataclass(frozen=True)
class ClaimResult:
    claim_id: str
    category: str
    tier: str
    reasons: tuple
    claimed_amount_usd: float
    matched_amount_usd: float
    support_ratio: float
    unattributed_in_period_usd: float


@dataclass(frozen=True)
class WalletControl:
    wallet_id: str
    control_proof: str
    status: str                   # VERIFIED / ATTESTED / UNVERIFIED
    evidence_available: bool


@dataclass(frozen=True)
class HardRiskOverlay:
    status: str                   # NONE / ELEVATED / SEVERE / UNKNOWN
    shares: tuple                 # (category, inflow-weighted share of all declared wallets)
    flagged: tuple                # categories at or above the de minimis or severe threshold
    screening_complete: bool      # False when any wallet lacks exposure figures or evidence


@dataclass(frozen=True)
class Assessment:
    customer_id: str
    customer_type: str
    route: str
    route_reasons: tuple
    claims: tuple
    coverage_ratio: float
    declared_total_usd: float
    observed_inflow_usd: float
    unattributed_share: float
    wallet_control: tuple
    hard_risk: HardRiskOverlay


# ----------------------------------------------------------------------- validation

def validate_config(config):
    if not isinstance(config, Config):
        raise ValueError("config must be a Config")
    validate_numeric_fields(config)
    validate_range(config.corroboration_floor, "corroboration_floor", 0.01, 1.0)
    validate_range(config.partial_floor, "partial_floor", 0.01, config.corroboration_floor)
    validate_range(config.period_grace_years, "period_grace_years", 0, 10)
    validate_range(config.amount_contradiction_multiple, "amount_contradiction_multiple", 1.0, 100.0)
    validate_range(config.different_source_support_ceiling, "different_source_support_ceiling",
                   0.0, config.partial_floor)
    validate_range(config.different_source_attributed_share, "different_source_attributed_share", 0.0, 1.0)
    validate_range(config.different_source_leftover_multiple, "different_source_leftover_multiple", 0.0, 100.0)
    validate_range(config.hard_risk_de_minimis_share, "hard_risk_de_minimis_share", 0.0, 1.0)
    for name in HARD_RISK_CATEGORIES:
        validate_range(getattr(config, "hard_risk_severe_" + name), "hard_risk_severe_" + name, 0.0, 1.0)


def _identifier(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _year(value, name):
    if type(value) is not int or not MIN_YEAR <= value <= MAX_YEAR:
        raise ValueError(f"{name} must be an integer year in [{MIN_YEAR}, {MAX_YEAR}]")
    return value


class _Facts:
    """Validated, config-independent facts for one declaration."""
    __slots__ = ("customer_id", "customer_type", "claims", "declared_total", "wallet_control",
                 "n_wallets", "any_unverified", "any_attested", "evidence_missing",
                 "earliest_first_seen", "observed_total", "unattributed_share", "pool",
                 "pool_keys", "unattributed_by_year", "excluded_pool", "supporting_attributed",
                 "supporting_total", "hard_risk_shares", "screening_unknown")


def prepare(declaration):
    """Validate a declaration and extract the facts every rule reads.

    Raises ValueError on any malformed or unregistered input. The returned object
    does not depend on Config, so one prepared declaration can be assessed under
    several configurations with identical facts.
    """
    if not isinstance(declaration, Declaration):
        raise ValueError("declaration must be a Declaration")
    facts = _Facts()
    facts.customer_id = _identifier(declaration.customer_id, "customer_id")
    facts.customer_type = canonical_choice(declaration.customer_type, CUSTOMER_TYPES, "customer_type")
    if not isinstance(declaration.claims, (tuple, list)) or not declaration.claims:
        raise ValueError("a declaration must carry at least one source claim")
    if not isinstance(declaration.wallets, (tuple, list)):
        raise ValueError("wallets must be a tuple or list")

    claims, seen_ids, declared_total = [], set(), 0.0
    for claim in declaration.claims:
        if not isinstance(claim, SourceClaim):
            raise ValueError("claims must be SourceClaim records")
        validate_numeric_fields(claim)
        claim_id = _identifier(claim.claim_id, "claim_id")
        if claim_id in seen_ids:
            raise ValueError("claim_id values must be unique within a declaration")
        seen_ids.add(claim_id)
        category = canonical_choice(claim.category, SOURCE_CATEGORIES, "source category")
        if not 0 < claim.claimed_amount_usd <= MAX_AMOUNT_USD:
            raise ValueError("claimed_amount_usd must be positive and within the supported range")
        start = _year(claim.period_start_year, "period_start_year")
        end = _year(claim.period_end_year, "period_end_year")
        if start > end:
            raise ValueError("period_start_year must not be after period_end_year")
        claims.append((claim_id, category, float(claim.claimed_amount_usd), start, end,
                       claim.document_supplied))
        declared_total += claim.claimed_amount_usd
    facts.claims = tuple(claims)
    facts.declared_total = declared_total

    control, seen_ids = [], set()
    pool, excluded, unattributed_by_year = {}, {}, {}
    observed_total = unattributed_total = 0.0
    supporting_attributed = supporting_total = 0.0
    weighted = {name: 0.0 for name in HARD_RISK_CATEGORIES}
    earliest = None
    evidence_missing = screening_unknown = any_unverified = any_attested = False
    for wallet in declaration.wallets:
        if not isinstance(wallet, WalletEvidence):
            raise ValueError("wallets must be WalletEvidence records")
        validate_numeric_fields(wallet)
        wallet_id = _identifier(wallet.wallet_id, "wallet_id")
        if wallet_id in seen_ids:
            raise ValueError("wallet_id values must be unique within a declaration")
        seen_ids.add(wallet_id)
        proof = canonical_choice(wallet.control_proof, CONTROL_PROOFS, "control_proof")
        status = CONTROL_STATUS[proof]
        any_unverified = any_unverified or status == "UNVERIFIED"
        any_attested = any_attested or status == "ATTESTED"
        control.append(WalletControl(wallet_id, proof, status, wallet.evidence_available))
        if not isinstance(wallet.inflows, (tuple, list)):
            raise ValueError("inflows must be a tuple or list")
        exposures = [getattr(wallet, "exposure_" + name) for name in HARD_RISK_CATEGORIES]

        if not wallet.evidence_available:
            if wallet.first_seen_date is not None or wallet.inflows or any(e is not None for e in exposures):
                raise ValueError("a wallet marked evidence_available=False must carry no evidence facts")
            evidence_missing = True
            continue

        first_seen = wallet.first_seen_date
        if not isinstance(first_seen, str):
            raise ValueError("first_seen_date is required when evidence is available")
        try:
            # The length and separator check keeps the accepted format identical on
            # every supported Python version; fromisoformat alone widened in 3.11.
            if len(first_seen) != 10 or first_seen[4] != "-" or first_seen[7] != "-":
                raise ValueError
            first_year = datetime.date.fromisoformat(first_seen).year
        except ValueError:
            raise ValueError("first_seen_date must be an ISO date (YYYY-MM-DD)") from None
        _year(first_year, "first_seen_date year")
        earliest = first_year if earliest is None else min(earliest, first_year)

        wallet_total = 0.0
        for fact in wallet.inflows:
            if not isinstance(fact, InflowFact):
                raise ValueError("inflows must be InflowFact records")
            year = _year(fact.year, "inflow year")
            if year < first_year:
                raise ValueError("an inflow cannot precede the wallet's first_seen_date")
            label = fact.counterparty_category
            if label not in _COUNTERPARTY_SET:      # exact registered value: fast path
                label = canonical_choice(label, COUNTERPARTY_CATEGORIES, "counterparty category")
            amount = fact.amount_usd
            if type(amount) not in (int, float) or not math.isfinite(amount) or not 0 <= amount <= MAX_AMOUNT_USD:
                raise ValueError("inflow amount_usd must be finite, non-negative and within range")
            wallet_total += amount
            if label == UNATTRIBUTED:
                unattributed_total += amount
                if status != "UNVERIFIED":
                    unattributed_by_year[year] = unattributed_by_year.get(year, 0.0) + amount
                    supporting_total += amount
            elif status != "UNVERIFIED":
                key = (year, label)
                pool[key] = pool.get(key, 0.0) + amount
                supporting_attributed += amount
                supporting_total += amount
            else:
                key = (year, label)
                excluded[key] = excluded.get(key, 0.0) + amount
        observed_total += wallet_total

        if any(e is None for e in exposures):
            screening_unknown = True
        known = 0.0
        for name, value in zip(HARD_RISK_CATEGORIES, exposures):
            if value is None:
                continue
            validate_range(value, "exposure_" + name, 0.0, 1.0)
            known += value
            weighted[name] += value * wallet_total
        if known > 1.0 + 1e-9:
            raise ValueError("hard-risk exposure shares of one wallet cannot sum above 1")

    facts.wallet_control = tuple(control)
    facts.n_wallets = len(control)
    facts.any_unverified = any_unverified
    facts.any_attested = any_attested
    facts.evidence_missing = evidence_missing
    facts.earliest_first_seen = earliest
    facts.observed_total = observed_total
    facts.unattributed_share = unattributed_total / observed_total if observed_total else 0.0
    facts.pool = pool
    facts.pool_keys = tuple(sorted(pool))
    facts.unattributed_by_year = unattributed_by_year
    facts.excluded_pool = excluded
    facts.supporting_attributed = supporting_attributed
    facts.supporting_total = supporting_total
    # Inflow-weighted share per category, in HARD_RISK_CATEGORIES order.
    facts.hard_risk_shares = tuple(
        (name, round(weighted[name] / observed_total, 6) if observed_total else 0.0)
        for name in HARD_RISK_CATEGORIES)
    facts.screening_unknown = screening_unknown
    return facts


# ----------------------------------------------------------------------------- rules

def _hard_risk_overlay(facts, config):
    shares = facts.hard_risk_shares
    thresholds = (config.hard_risk_severe_sanctioned, config.hard_risk_severe_mixer,
                  config.hard_risk_severe_darknet, config.hard_risk_severe_scam)
    de_minimis = config.hard_risk_de_minimis_share
    severe, elevated = [], []
    for (name, share), threshold in zip(shares, thresholds):
        if share <= 0:
            continue
        if share >= threshold:
            severe.append(name)
        # Sanctioned exposure has no de minimis: any positive share is at least ELEVATED.
        if name == "sanctioned" or share >= de_minimis:
            elevated.append(name)
    complete = not (facts.screening_unknown or facts.evidence_missing)
    if severe:
        return HardRiskOverlay("SEVERE", shares, tuple(severe), complete)
    if not complete:
        return HardRiskOverlay("UNKNOWN", shares, tuple(elevated), complete)
    if elevated:
        return HardRiskOverlay("ELEVATED", shares, tuple(elevated), complete)
    return HardRiskOverlay("NONE", shares, (), complete)


def _standard_review_permitted(facts, overlay, tiers, total_contradicted):
    """The only path to the lowest-scrutiny route. Every condition must hold; anything
    unknown or missing makes one of them false."""
    return (facts.n_wallets > 0
            and not facts.any_unverified
            and not facts.evidence_missing
            and overlay.status == "NONE"
            and not total_contradicted
            and all(tier == "CORROBORATED" for tier in tiers))


def assess(facts, config):
    """Apply the rules to prepared facts. Pure function of (facts, config)."""
    grace = config.period_grace_years
    claims = facts.claims
    all_evidence = facts.n_wallets > 0 and not facts.evidence_missing

    # Allocate attributed inflow to claims: most specific claim first, each cell once.
    pool = dict(facts.pool)
    matched = [0.0] * len(claims)
    order = sorted(range(len(claims)),
                   key=lambda i: (len(EXPECTED_COUNTERPARTIES[claims[i][1]]), i))
    for i in order:
        _, category, need, start, end, _ = claims[i]
        expected = EXPECTED_COUNTERPARTIES[category]
        lo, hi = start - grace, end + grace
        for key in facts.pool_keys:
            if key[0] < lo:
                continue
            if key[0] > hi:
                break
            if key[1] not in expected:
                continue
            available = pool[key]
            if available <= 0:
                continue
            take = available if available < need else need
            pool[key] = available - take
            matched[i] += take
            need -= take
            if need <= 0:
                break
    leftover_attributed = sum(pool.values())
    attributed_share = (facts.supporting_attributed / facts.supporting_total
                        if facts.supporting_total else 0.0)

    results, tiers = [], []
    for i, (claim_id, category, amount, start, end, document) in enumerate(claims):
        ratio = matched[i] / amount
        lo, hi = start - grace, end + grace
        unattributed = sum(v for year, v in facts.unattributed_by_year.items() if lo <= year <= hi)
        shortfall = amount - matched[i]
        reasons = []

        if (all_evidence and facts.earliest_first_seen is not None
                and end + grace < facts.earliest_first_seen):
            tier = "CONTRADICTED"
            reasons.append("TIMELINE_PRECEDES_WALLET_HISTORY")
        elif all_evidence and amount > config.amount_contradiction_multiple * facts.observed_total:
            tier = "CONTRADICTED"
            reasons.append("CLAIM_EXCEEDS_TOTAL_OBSERVED_INFLOW")
        elif (all_evidence and not facts.any_unverified
              and ratio < config.different_source_support_ceiling
              and attributed_share >= config.different_source_attributed_share
              and leftover_attributed >= config.different_source_leftover_multiple * amount):
            tier = "CONTRADICTED"
            reasons.append("ATTRIBUTED_INFLOW_SHOWS_DIFFERENT_SOURCE")
        elif ratio >= config.corroboration_floor:
            tier = "CORROBORATED"
            reasons.append("SUPPORT_MEETS_CORROBORATION_FLOOR")
            if (not document and (category in DOCUMENT_DEPENDENT_SOURCES
                                  or facts.customer_type in DOCUMENT_DEPENDENT_CUSTOMER_TYPES)):
                tier = "PARTIALLY_CORROBORATED"
                reasons.append("DOCUMENT_REQUIRED_NOT_SUPPLIED")
            if category in ATYPICAL_SOURCES[facts.customer_type]:
                tier = "PARTIALLY_CORROBORATED"
                reasons.append("SOURCE_ATYPICAL_FOR_CUSTOMER_TYPE")
        elif ratio >= config.partial_floor:
            tier = "PARTIALLY_CORROBORATED"
            reasons.append("SUPPORT_PARTIAL")
        else:
            tier = "UNCORROBORATED"
            reasons.append("NO_CONSISTENT_INFLOW_IN_PERIOD" if matched[i] <= 0
                           else "SUPPORT_BELOW_PARTIAL_FLOOR")

        if tier in ("PARTIALLY_CORROBORATED", "UNCORROBORATED") and shortfall > 0:
            if unattributed >= shortfall:
                reasons.append("UNATTRIBUTED_INFLOW_COULD_EXPLAIN_GAP")
            expected = EXPECTED_COUNTERPARTIES[category]
            if any(lo <= year <= hi and label in expected and value > 0
                   for (year, label), value in facts.excluded_pool.items()):
                reasons.append("CONSISTENT_INFLOW_IN_UNVERIFIED_WALLET")
            if facts.evidence_missing:
                reasons.append("EVIDENCE_UNAVAILABLE_FOR_A_WALLET")

        tiers.append(tier)
        results.append(ClaimResult(claim_id, category, tier, tuple(reasons), amount,
                                   round(matched[i], 2), round(ratio, 4), round(unattributed, 2)))

    overlay = _hard_risk_overlay(facts, config)
    total_contradicted = (all_evidence and facts.declared_total
                          > config.amount_contradiction_multiple * facts.observed_total)

    route_reasons = []
    if "CONTRADICTED" in tiers:
        route_reasons.append("CLAIM_CONTRADICTED")
    if total_contradicted:
        route_reasons.append("DECLARED_TOTAL_EXCEEDS_OBSERVED_INFLOW")
    if overlay.status == "SEVERE":
        route_reasons.append("HARD_RISK_SEVERE")
    escalate = bool(route_reasons)
    if facts.n_wallets == 0:
        route_reasons.append("NO_WALLETS_DECLARED")
    if facts.any_unverified:
        route_reasons.append("WALLET_CONTROL_UNVERIFIED")
    if facts.evidence_missing:
        route_reasons.append("WALLET_EVIDENCE_UNAVAILABLE")
    if facts.screening_unknown:
        route_reasons.append("HARD_RISK_SCREENING_UNAVAILABLE")
    if overlay.status != "SEVERE" and overlay.flagged:
        route_reasons.append("HARD_RISK_ELEVATED")
    if "PARTIALLY_CORROBORATED" in tiers or "UNCORROBORATED" in tiers:
        route_reasons.append("CLAIM_NOT_FULLY_CORROBORATED")

    if escalate:
        route = "ESCALATE"
    elif _standard_review_permitted(facts, overlay, tiers, total_contradicted):
        route = "STANDARD_REVIEW"
        route_reasons.append("ALL_CLAIMS_CORROBORATED")
        if facts.any_attested:
            route_reasons.append("CONTROL_ATTESTED_NOT_CRYPTOGRAPHIC")
    else:
        route = "REQUEST_INFORMATION"

    coverage = sum(matched) / facts.declared_total
    return Assessment(
        customer_id=facts.customer_id, customer_type=facts.customer_type, route=route,
        route_reasons=tuple(route_reasons), claims=tuple(results),
        coverage_ratio=round(coverage, 4), declared_total_usd=facts.declared_total,
        observed_inflow_usd=round(facts.observed_total, 2),
        unattributed_share=round(facts.unattributed_share, 4),
        wallet_control=facts.wallet_control, hard_risk=overlay)


def score_declaration(declaration, config=None):
    """Assess one declaration. Raises ValueError on malformed input."""
    config = Config() if config is None else config
    validate_config(config)
    return assess(prepare(declaration), config)


def explain(assessment):
    """The written basis for a human reviewer, built from the reason codes."""
    lines = [f"{assessment.customer_id} ({assessment.customer_type}): route {assessment.route}. "
             f"Declared ${assessment.declared_total_usd:,.0f}; declared wallets received "
             f"${assessment.observed_inflow_usd:,.0f}, {assessment.unattributed_share:.0%} of it "
             f"unattributed. Coverage ratio {assessment.coverage_ratio:.2f}."]
    for code in assessment.route_reasons:
        lines.append(f"  route  {code}: {REASONS[code]}")
    for claim in assessment.claims:
        lines.append(f"  claim  {claim.claim_id} {claim.category} ${claim.claimed_amount_usd:,.0f}: "
                     f"{claim.tier}, support {claim.support_ratio:.2f}")
        for code in claim.reasons:
            lines.append(f"         {code}: {REASONS[code]}")
    for wallet in assessment.wallet_control:
        lines.append(f"  wallet {wallet.wallet_id}: control {wallet.status} ({wallet.control_proof}), "
                     f"evidence {'available' if wallet.evidence_available else 'unavailable'}")
    overlay = assessment.hard_risk
    shares = ", ".join(f"{name} {share:.2%}" for name, share in overlay.shares if share > 0)
    lines.append(f"  hard-risk overlay {overlay.status}" + (f" ({shares})" if shares else ""))
    return "\n".join(lines)


# ---------------------------------------------------------------- row / CSV adapter

def _flag(value, name):
    if type(value) is bool:
        return value
    token = str(value).strip().casefold()
    if token in ("1", "true"):
        return True
    if token in ("0", "false"):
        return False
    raise ValueError(f"{name} must be a boolean flag (1/0 or true/false)")


def _integer(value, name):
    if type(value) is int:
        return value
    try:
        return int(str(value).strip())
    except ValueError:
        raise ValueError(f"{name} must be an integer") from None


def _number(value, name):
    if type(value) in (int, float):
        return value
    try:
        return float(str(value).strip())
    except ValueError:
        raise ValueError(f"{name} must be a number") from None


def _optional_number(value, name):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _number(value, name)


def declarations_from_rows(declaration_rows, wallet_rows, inflow_rows):
    """Build Declaration records from the three input tables (see reference-data/).

    A blank exposure cell means not screened and a blank first_seen_date means no
    date; neither is replaced with a default. A row that refers to an unknown
    customer or wallet raises ValueError.
    """
    inflows = {}
    for row in inflow_rows:
        inflows.setdefault(row["wallet_id"], []).append(InflowFact(
            year=_integer(row["year"], "year"),
            counterparty_category=row["counterparty_category"],
            amount_usd=_number(row["amount_usd"], "amount_usd")))
    order, types, claims, wallets = [], {}, {}, {}
    for row in declaration_rows:
        customer_id = row["customer_id"]
        if customer_id not in types:
            order.append(customer_id)
            types[customer_id] = row["customer_type"]
            claims[customer_id] = []
            wallets[customer_id] = []
        elif types[customer_id] != row["customer_type"]:
            raise ValueError("one customer_id carries two customer types")
        claims[customer_id].append(SourceClaim(
            claim_id=row["claim_id"], category=row["source_category"],
            claimed_amount_usd=_number(row["claimed_amount_usd"], "claimed_amount_usd"),
            period_start_year=_integer(row["period_start_year"], "period_start_year"),
            period_end_year=_integer(row["period_end_year"], "period_end_year"),
            document_supplied=_flag(row["document_supplied"], "document_supplied")))
    used = set()
    for row in wallet_rows:
        customer_id = row["customer_id"]
        if customer_id not in wallets:
            raise ValueError("a wallet row refers to a customer with no declaration")
        wallet_id = row["wallet_id"]
        used.add(wallet_id)
        first_seen = row["first_seen_date"]
        wallets[customer_id].append(WalletEvidence(
            wallet_id=wallet_id, control_proof=row["control_proof"],
            evidence_available=_flag(row["evidence_available"], "evidence_available"),
            first_seen_date=first_seen if isinstance(first_seen, str) and first_seen.strip() else None,
            inflows=tuple(inflows.get(wallet_id, ())),
            **{"exposure_" + name: _optional_number(row["exposure_" + name], "exposure_" + name)
               for name in HARD_RISK_CATEGORIES}))
    if set(inflows) - used:
        raise ValueError("an inflow row refers to a wallet that was not declared")
    return [Declaration(customer_id=customer_id, customer_type=types[customer_id],
                        claims=tuple(claims[customer_id]), wallets=tuple(wallets[customer_id]))
            for customer_id in order]


def load_declarations(data_dir):
    """Read declarations.csv, wallets.csv and inflows.csv from a directory."""
    tables = []
    for name in ("declarations.csv", "wallets.csv", "inflows.csv"):
        with open(os.path.join(data_dir, name), newline="") as fh:
            tables.append(list(csv.DictReader(fh)))
    return declarations_from_rows(*tables)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    source = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "reference-data")
    declarations = load_declarations(source)
    assessments = [score_declaration(d) for d in declarations]
    counts = {route: 0 for route in ROUTES}
    for a in assessments:
        counts[a.route] += 1
    print(f"{len(assessments)} declarations from {source}: {counts}\n")
    shown = set()
    for a in assessments:
        if a.route not in shown:
            shown.add(a.route)
            print(explain(a), "\n")
