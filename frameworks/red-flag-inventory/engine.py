"""
Red-flag inventory engine — deterministic reconciliation of extracted red flags
(and, in a second mode, regulatory-development items) against a controlled inventory.

Four stages, each a pure function of its inputs:

  1. verify_quote     a candidate's quote must appear verbatim in the source text it
                      cites. Only whitespace and typographic quote marks are normalized;
                      an altered, paraphrased, stitched or absent quote is rejected.
  2. reconcile        each verified candidate is classified against the inventory:
                        DUPLICATE  same source, same quote, already recorded
                        VARIANT    same red flag, new wording or new source
                        NEW        no existing entry covers it
                        REVIEW     the matcher is not sure — a person decides
                      A merge (VARIANT) needs the same canonical form as a recorded
                      wording — the same terms and numbers in the same order — and a
                      unique target. Anything short of that is REVIEW or NEW.
  3. apply_approval   the ONLY function that changes an inventory, and only on an
                      approval record from a named reviewer bound to the exact run and
                      inventory it was reviewed against.
  4. run log          every run and every approval is appended to a hash-chained log
                      with content hashes of what was read, proposed and approved.

horizon_scan applies the same matcher to regulatory-development items against a log
of prior matters and carries NEW / UPDATED / UNCHANGED / REVIEW / NOT_SEEN forward
between scans, so a recurring scan reports only what changed.

The engine never reads the clock, the network or a model. Same inputs -> same output.
It proposes; it does not decide what belongs in the inventory.
"""
from __future__ import annotations

import argparse
import functools
import heapq
import json
import math
import os
import re
import sys
from collections import namedtuple
from dataclasses import asdict, dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from _lib import provenance, validation  # noqa: E402

INVENTORY_SCHEMA = "red-flag-inventory/1"
RUN_SCHEMA = "red-flag-run/1"
HORIZON_LOG_SCHEMA = "regulatory-horizon-log/1"
HORIZON_REPORT_SCHEMA = "regulatory-horizon-report/1"
GENESIS = "0" * 64

DUPLICATE, VARIANT, NEW, REVIEW, REJECTED = "DUPLICATE", "VARIANT", "NEW", "REVIEW", "REJECTED_QUOTE"
PROPOSED, NO_ACTION, SUPPRESSED = "PROPOSED", "NO_ACTION", "SUPPRESSED"
DECISIONS = ("ACCEPT", "ATTACH", "CREATE", "REJECT")
HORIZON_TYPES = ("RULEMAKING", "LEGISLATION", "ENFORCEMENT", "GUIDANCE", "CONSULTATION",
                 "POLICY_STATEMENT", "DEADLINE")
# A reviewer is a person. These placeholders are refused as a reviewer name.
NON_PERSON_REVIEWERS = {"", "system", "engine", "auto", "automation", "automated", "bot", "script",
                        "pipeline", "n/a", "na", "none", "unknown", "tbd"}
MIN_QUOTE_WORDS = 5


@dataclass(frozen=True)
class MatcherConfig:
    """The matcher's dials. The defaults are the deployed operating point."""
    merge_threshold: float = 0.80      # weighted Jaccard floor for a merge
    review_threshold: float = 0.45     # at or above -> REVIEW; below -> NEW
    residual_budget: int = 0           # unmatched terms tolerated per side
    max_generic_residue: int = 3       # unmatched scaffolding terms tolerated per side
    min_shared_terms: int = 3          # a merge needs at least this many shared terms
    require_numeric_agreement: bool = True
    require_order_agreement: bool = True
    top_k: int = 5

    def validate(self):
        validation.validate_numeric_fields(self)
        validation.validate_range(self.merge_threshold, "merge_threshold", 0.0, 1.0)
        validation.validate_range(self.review_threshold, "review_threshold", 0.0, 1.0)
        if self.review_threshold > self.merge_threshold:
            raise ValueError("review_threshold must not exceed merge_threshold")
        for name in ("residual_budget", "max_generic_residue", "min_shared_terms"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.top_k < 1:
            raise ValueError("top_k must be >= 1")
        return self


DEFAULT_CONFIG = MatcherConfig()


# =============================================================================================
# 1. Quote verification
# =============================================================================================
_QUOTE_MARKS = {ord(c): "'" for c in "\u2018\u2019\u201a\u201b\u2039\u203a"}
_QUOTE_MARKS.update({ord(c): '"' for c in "\u201c\u201d\u201e\u201f\u00ab\u00bb"})
_ELLIPSIS = re.compile(r"\s*(?:\[\s*(?:\.\.\.|\u2026)\s*\]|\.\.\.|\u2026)\s*")

QuoteCheck = namedtuple("QuoteCheck", "verified reason start end")


@functools.lru_cache(maxsize=100_000)
def normalize_quote(text: str) -> str:
    """The ONLY normalization quote verification applies: typographic quote marks to
    plain ones, and any run of whitespace to one space. Case, punctuation, hyphens and
    digits are compared exactly as written."""
    if not isinstance(text, str):
        raise ValueError("quote and source text must be strings")
    return " ".join(text.translate(_QUOTE_MARKS).split())


@functools.lru_cache(maxsize=50_000)
def verify_quote(quote: str, source_text: str) -> QuoteCheck:
    """Does ``quote`` appear verbatim, as one contiguous span, in ``source_text``?"""
    q, s = normalize_quote(quote), normalize_quote(source_text)
    if not q:
        return QuoteCheck(False, "EMPTY", -1, -1)
    if len(q.split()) < MIN_QUOTE_WORDS:
        return QuoteCheck(False, "TOO_SHORT", -1, -1)
    at = s.find(q)
    if at >= 0:
        return QuoteCheck(True, "VERBATIM", at, at + len(q))
    fragments = [f for f in _ELLIPSIS.split(q) if f]
    if len(fragments) > 1:
        cursor = 0
        for fragment in fragments:
            cursor = s.find(fragment, cursor)
            if cursor < 0:
                break
            cursor += len(fragment)
        else:
            return QuoteCheck(False, "NON_CONTIGUOUS", -1, -1)
    if q.casefold() in s.casefold():
        return QuoteCheck(False, "CASE_ALTERED", -1, -1)
    return QuoteCheck(False, "NOT_FOUND", -1, -1)


def quote_sha256(quote: str) -> str:
    return provenance.sha256_text(normalize_quote(quote))


def fingerprint(source_id: str, quote: str) -> str:
    """Identity of one extraction: this source, this exact (normalized) quote."""
    return provenance.sha256_text(source_id.strip() + "\n" + normalize_quote(quote))


# =============================================================================================
# 2. Signatures — what the matcher compares
# =============================================================================================
# Words dropped before comparison: articles, auxiliaries, pronouns and hedges. Nothing that
# carries direction, negation, quantity or role is in this list — prepositions and
# conjunctions are compared like any other term. A word left out of this list costs a
# REVIEW; a word wrongly put in it could hide a difference.
_DROP = frozenset("""a an the is are was were be been being am has have had do does did that which
who whom whose this these those it its their his her they them he she may might can could there such
also so any some""".split())

# Function words that say the same thing. Applied before stemming.
_FOLD = {"into": "to", "onto": "to", "under": "below", "beneath": "below", "inside": "within",
         "via": "through", "among": "between", "across": "between", "following": "after",
         "no": "neg", "not": "neg", "without": "neg", "never": "neg", "non": "neg", "cannot": "neg"}
_NUMBER_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
                 "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
                 "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
                 "seventy": "70", "eighty": "80", "ninety": "90", "hundred": "100", "thousand": "1000"}
_IRREGULAR = {"sent": "send", "paid": "pay", "made": "make", "took": "take", "taken": "take",
              "held": "hold", "bought": "buy", "sold": "sell", "gave": "give", "given": "give",
              "kept": "keep", "left": "leave", "built": "build", "shown": "show", "known": "know",
              "people": "person", "monies": "money", "withdrawn": "withdraw", "withdrew": "withdraw"}
_PROTECTED = frozenset("""incoming outgoing during nothing something anything thing proceeds news
series species always less process access address business""".split())


def _stem(word: str) -> str:
    """A light, deterministic inflection stripper. It only has to treat both sides alike."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word in _PROTECTED or len(word) <= 3:
        return word
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif word.endswith("sses"):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("eed"):
            word = word[:-len(suffix)]
            if len(word) >= 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    return word


# A general compliance vocabulary: words treated as one term. First word names the group.
_SYNONYM_GROUPS = [
    "customer client accountholder", "company corporation firm entity", "cash currency",
    "withdraw withdrawal", "buy purchase acquire acquisition", "sell sale", "send remit transmit",
    "transfer wire", "pay payment", "fund funds money", "jurisdiction country territory",
    "threshold limit", "purpose rationale reason", "business commercial",
    "apparent evident clear obvious", "unrelated unconnected", "individual person",
    "several multiple numerous many", "immediate immediately prompt promptly", "shortly soon",
    "occupation profession employment", "stated declared", "documentation document paperwork",
    "identification identity id", "altered modified tampered", "refuse decline", "source origin",
    "frequent repeated recurring", "small minor", "large substantial sizeable",
    "related linked connected", "goods merchandise", "shipment consignment cargo",
    "beneficiary payee recipient", "originator sender payer", "charity charitable",
    "relative family", "dormant dormancy inactive inactivity", "new newly recent recently",
    "amount sum", "move movement shift", "month monthly", "day daily", "time occasion",
    "cryptoasset cryptocurrency", "invoice bill", "open opening", "close closure closing",
]
_PHRASES = [
    ("account holder", "customer"), ("third party", "thirdparty"), ("third parties", "thirdparty"),
    ("high risk", "highrisk"), ("higher risk", "highrisk"), ("a number of", "several"),
    ("virtual asset", "cryptoasset"), ("virtual assets", "cryptoasset"),
    ("virtual currency", "cryptoasset"), ("letter of credit", "lettercredit"),
    ("documentary credit", "lettercredit"), ("politically exposed person", "pep"),
    ("non profit", "nonprofit"), ("ordering party", "originator"), ("real estate", "property"),
    ("source of funds", "sourcefunds"), ("source of wealth", "sourcewealth"),
    ("with no", "neg"), ("in which", "inwhich"),
]
# Scaffolding: words that frame a statement without changing which red flag it is. These,
# and only these, may be left unmatched in a merge.
_GENERIC_WORDS = """pattern instance case situation example activity behaviour behavior indicator sign
involve involving observe show appear seem occur where when manner way make conduct perform
undertake carry inwhich""".split()

_CANON = {}
for _group in _SYNONYM_GROUPS:
    _members = _group.split()
    for _member in _members:
        _CANON[_stem(_member)] = _stem(_members[0])
_PHRASE_TABLE = {}          # first word -> [(following words, canonical term)], longest first
for _phrase, _target in sorted(_PHRASES, key=lambda pair: -len(pair[0].split())):
    _words = _phrase.split()
    _PHRASE_TABLE.setdefault(_words[0], []).append((_words[1:], _target))
GENERIC = frozenset(_CANON.get(_stem(w), _stem(w)) for w in _GENERIC_WORDS)

_WORD = re.compile(r"[a-z]+|\d+(?:\.\d+)?")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_POSSESSIVE = re.compile(r"'s\b")

Signature = namedtuple("Signature", "terms generic numbers stream")
_TOKEN_CACHE = {}


def _canonical(word: str) -> str:
    token = _TOKEN_CACHE.get(word)
    if token is None:
        stem = _stem(_FOLD.get(word, word))
        token = _TOKEN_CACHE[word] = _CANON.get(stem, stem)
    return token


@functools.lru_cache(maxsize=200_000)
def signature(text: str) -> Signature:
    """Reduce a statement to what the matcher compares.

    terms    canonical terms (stemmed, synonym-folded); prepositions, negations and
             conjunctions included, scaffolding and dropped words excluded
    generic  scaffolding terms present
    numbers  every number, sorted (so 10,000 never equals 1,000)
    stream   terms and numbers in the order written — the statement's canonical form.
             Two statements with the same stream say the same thing in the same order.
    """
    lowered = normalize_quote(text).lower().replace("%", " percent ")
    lowered = _POSSESSIVE.sub("", _THOUSANDS.sub("", lowered))
    raw = _WORD.findall(lowered)
    terms, generic, numbers, stream = set(), set(), [], []
    i = 0
    while i < len(raw):
        word = raw[i]
        token = None
        for rest, target in _PHRASE_TABLE.get(word, ()):
            if raw[i + 1:i + 1 + len(rest)] == rest:
                token = target
                i += 1 + len(rest)
                break
        if token is None:
            i += 1
            if word[0].isdigit():
                number = word.rstrip("0").rstrip(".") if "." in word else word
                numbers.append(number)
                stream.append("#" + number)
                continue
            if word in _NUMBER_WORDS:
                numbers.append(_NUMBER_WORDS[word])
                stream.append("#" + _NUMBER_WORDS[word])
                continue
            if word in _DROP:
                continue
            token = _canonical(word)
        if token in GENERIC:
            generic.add(token)
        else:
            terms.add(token)
            stream.append(token)
    return Signature(frozenset(terms), frozenset(generic), tuple(sorted(numbers)), tuple(stream))


class WordingIndex:
    """An inverted index over recorded wordings, each owned by one inventory entry."""

    RETRIEVAL_TERMS = 6     # a wording is compared if it shares one of the statement's
    RETRIEVAL_POOL = 12     # six most distinctive terms; the strongest twelve are scored

    def __init__(self, wordings):
        """wordings: list of (owner_id, label, Signature)."""
        self.wordings = wordings
        owners_per_term = {}
        for owner, _label, sig in wordings:
            for term in sig.terms:
                owners_per_term.setdefault(term, set()).add(owner)
        self.n_owners = len({owner for owner, _l, _s in wordings})
        self._idf = {t: 1.0 + math.log((self.n_owners + 1) / (len(o) + 1))
                     for t, o in owners_per_term.items()}
        self._unseen = 1.0 + math.log(self.n_owners + 1)
        self.postings = {}
        self.totals = []
        for at, (_owner, _label, sig) in enumerate(wordings):
            self.totals.append(sum(self.weight(t) for t in sig.terms))
            for term in sig.terms:
                self.postings.setdefault(term, []).append(at)

    def weight(self, term: str) -> float:
        return self._idf.get(term, self._unseen)

    def analyse(self, sig: Signature, top_k: int) -> list:
        """The strongest recorded wordings for ``sig``, each with the evidence a reviewer
        needs: what matched, what did not, whether the numbers agree and whether the two
        statements have the same canonical form.

        Retrieval is by the statement's most distinctive terms. A wording that contains
        every term of the statement necessarily contains those, so nothing that could
        qualify as a merge is skipped; every wording tied at full coverage is scored."""
        idf, unseen = self._idf, self._unseen
        weights = {term: idf.get(term, unseen) for term in sig.terms}
        distinctive = sorted(weights, key=lambda t: (-weights[t], t))[:self.RETRIEVAL_TERMS]
        partial = {}
        for term in distinctive:
            w = weights[term]
            for at in self.postings.get(term, ()):
                partial[at] = partial.get(at, 0.0) + w
        if not partial:
            return []
        full = sum(weights[t] for t in distinctive) - 1e-9
        pool = [at for _w, at in heapq.nsmallest(self.RETRIEVAL_POOL,
                                                 ((-w, at) for at, w in partial.items()))]
        if partial[pool[-1]] >= full:       # more wordings may be tied at full coverage
            chosen = set(pool)
            pool += sorted(at for at, w in partial.items() if w >= full and at not in chosen)
        own_total = sum(weights.values())
        scored = []
        for at in pool:
            other = self.wordings[at][2]
            shared = sum(weights[t] for t in sig.terms & other.terms)
            union = own_total + self.totals[at] - shared
            scored.append((shared / union if union else 1.0, at))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        keep = min(top_k, len(scored))
        while keep < len(scored) and scored[keep][0] >= scored[top_k - 1][0] - 1e-12:
            keep += 1
        out = []
        for score, at in scored[:keep]:
            owner, label, other = self.wordings[at]
            out.append({
                "flag_id": owner,
                "wording": label,
                "score": round(score, 4),
                "n_shared": len(sig.terms & other.terms),
                "n_candidate_only": len(sig.terms - other.terms),
                "n_entry_only": len(other.terms - sig.terms),
                "n_generic_candidate_only": len(sig.generic - other.generic),
                "n_generic_entry_only": len(other.generic - sig.generic),
                "numbers_agree": sig.numbers == other.numbers,
                "order_agrees": sig.stream == other.stream,
                "_at": at,
            })
        return out

    def explain(self, sig: Signature, ev: dict) -> dict:
        """The reviewer-facing detail for one comparison: the terms themselves."""
        other = self.wordings[ev["_at"]][2]
        detail = {k: v for k, v in ev.items() if k != "_at"}
        detail.update(
            shared_terms=sorted(sig.terms & other.terms),
            candidate_only=sorted(sig.terms - other.terms),
            entry_only=sorted(other.terms - sig.terms),
            scaffolding_candidate_only=sorted(sig.generic - other.generic),
            scaffolding_entry_only=sorted(other.generic - sig.generic),
            numbers_candidate=list(sig.numbers), numbers_entry=list(other.numbers))
        return detail


def merge_eligible(ev: dict, config: MatcherConfig) -> bool:
    return (ev["score"] >= config.merge_threshold
            and ev["n_shared"] >= config.min_shared_terms
            and ev["n_candidate_only"] <= config.residual_budget
            and ev["n_entry_only"] <= config.residual_budget
            and ev["n_generic_candidate_only"] <= config.max_generic_residue
            and ev["n_generic_entry_only"] <= config.max_generic_residue
            and (ev["numbers_agree"] or not config.require_numeric_agreement)
            and (ev["order_agrees"] or not config.require_order_agreement))


def decide(evidence: list, config: MatcherConfig = DEFAULT_CONFIG):
    """(outcome, matched_flag_id, reasons, decisive_evidence). outcome is 'MERGE', REVIEW
    or NEW; decisive_evidence is the comparison the outcome rests on (None for NEW with
    nothing retrieved).

    A merge requires exactly one eligible entry. Doubt of any kind resolves to REVIEW."""
    if not evidence:
        return NEW, "", ["NO_SHARED_DISTINCTIVE_TERMS"], None
    eligible = {}
    for ev in evidence:
        if merge_eligible(ev, config):
            eligible.setdefault(ev["flag_id"], ev)
    if len(eligible) == 1:
        flag_id, ev = next(iter(eligible.items()))
        return "MERGE", flag_id, ["SAME_CANONICAL_FORM"], ev
    best = evidence[0]
    if len(eligible) > 1:
        return REVIEW, best["flag_id"], ["AMBIGUOUS_MATCH"], best
    if best["score"] < config.review_threshold:
        return NEW, "", ["BELOW_REVIEW_THRESHOLD"], best
    reasons = []
    if best["n_candidate_only"] or best["n_entry_only"]:
        reasons.append("UNMATCHED_TERMS")
    if not best["numbers_agree"]:
        reasons.append("NUMBERS_DIFFER")
    if not reasons and not best["order_agrees"]:
        reasons.append("SAME_TERMS_DIFFERENT_ORDER")
    if (best["n_generic_candidate_only"] > config.max_generic_residue
            or best["n_generic_entry_only"] > config.max_generic_residue):
        reasons.append("EXCESS_SCAFFOLDING")
    if best["n_shared"] < config.min_shared_terms:
        reasons.append("TOO_FEW_SHARED_TERMS")
    if best["score"] < config.merge_threshold:
        reasons.append("BELOW_MERGE_THRESHOLD")
    return REVIEW, best["flag_id"], reasons or ["NOT_ELIGIBLE"], best


# =============================================================================================
# Inventory handling
# =============================================================================================
_FLAG_ID = re.compile(r"^RF-\d{6}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _copy(obj):
    """An independent copy of JSON data (inventories, logs)."""
    return json.loads(json.dumps(obj))


def canonical_bytes(obj) -> bytes:
    """The one on-disk serialization. Byte-identical for equal content."""
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def content_sha256(obj) -> str:
    return provenance.sha256_bytes(canonical_bytes(obj))


def _require_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def validate_inventory(inventory: dict) -> dict:
    if not isinstance(inventory, dict) or inventory.get("schema") != INVENTORY_SCHEMA:
        raise ValueError(f"inventory schema must be {INVENTORY_SCHEMA}")
    if type(inventory.get("version")) is not int or inventory["version"] < 1:
        raise ValueError("inventory version must be a positive integer")
    entries = inventory.get("entries")
    if not isinstance(entries, list):
        raise ValueError("inventory entries must be a list")
    seen = set()
    for entry in entries:
        flag_id = entry.get("flag_id") if isinstance(entry, dict) else None
        if not isinstance(flag_id, str) or not _FLAG_ID.match(flag_id) or flag_id in seen:
            raise ValueError("every inventory entry needs a unique flag_id of the form RF-000000")
        seen.add(flag_id)
        _require_text(entry.get("statement"), f"{flag_id}.statement")
        sources = entry.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"{flag_id} must cite at least one source")
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError(f"{flag_id} has a malformed source")
            _require_text(source.get("source_id"), f"{flag_id}.sources.source_id")
            _require_text(source.get("quote"), f"{flag_id}.sources.quote")
    return inventory


def validate_candidate(candidate: dict) -> dict:
    if not isinstance(candidate, dict):
        raise ValueError("a candidate must be an object")
    _require_text(candidate.get("candidate_id"), "candidate_id")
    source = candidate.get("source")
    if not isinstance(source, dict):
        raise ValueError(f"{candidate['candidate_id']}: source must be an object")
    _require_text(source.get("source_id"), f"{candidate['candidate_id']}.source.source_id")
    for name in ("quote", "source_text"):
        if not isinstance(candidate.get(name), str):
            raise ValueError(f"{candidate['candidate_id']}: {name} must be a string")
    return candidate


class InventoryIndex:
    """Exact fingerprints (for DUPLICATE) plus, built on first use, the wording index."""

    def __init__(self, inventory: dict):
        validate_inventory(inventory)
        self._entries = inventory["entries"]
        self._index = None
        self.fingerprints = {}
        for entry in self._entries:
            for source in entry["sources"]:
                self.fingerprints[fingerprint(source["source_id"], source["quote"])] = entry["flag_id"]

    def explain(self, sig: Signature, ev: dict) -> dict:
        return self._index.explain(sig, ev)

    def analyse(self, sig: Signature, top_k: int) -> list:
        if self._index is None:
            wordings = []
            for entry in self._entries:
                seen = set()
                texts = [("statement", entry["statement"])]
                texts += [(source["source_id"], source["quote"]) for source in entry["sources"]]
                for label, text in texts:
                    wording = signature(text)
                    if wording not in seen:
                        seen.add(wording)
                        wordings.append((entry["flag_id"], label, wording))
            self._index = WordingIndex(wordings)
        return self._index.analyse(sig, top_k)


# =============================================================================================
# The append-only run log
# =============================================================================================
def append_entry(entries: list, payload: dict) -> dict:
    """Chain ``payload`` to the log. Each entry commits to its predecessor's hash, so an
    edited, removed or reordered entry breaks every hash after it."""
    body = dict(payload)
    body["seq"] = len(entries) + 1
    body["prev_sha256"] = entries[-1]["entry_sha256"] if entries else GENESIS
    body["entry_sha256"] = provenance.sha256_json(body)
    entries.append(body)
    return body


def verify_chain(entries: list) -> bool:
    previous = GENESIS
    for at, entry in enumerate(entries, start=1):
        body = {k: v for k, v in entry.items() if k != "entry_sha256"}
        if (entry.get("seq") != at or entry.get("prev_sha256") != previous
                or entry.get("entry_sha256") != provenance.sha256_json(body)):
            return False
        previous = entry["entry_sha256"]
    return True


def _log_state(entries):
    """What earlier runs already put in front of a reviewer."""
    pending, decided = {}, {}
    for entry in entries:
        if entry.get("kind") == "RECONCILE":
            for result in entry["results"]:
                if result["disposition"] == PROPOSED:
                    pending[result["fingerprint"]] = (entry["inventory_sha256"], result["proposal_id"],
                                                      result["classification"], result["matched_flag_id"])
        elif entry.get("kind") == "APPROVAL":
            for decision in entry["decisions"]:
                decided[decision["fingerprint"]] = (decision["decision"], decision["proposal_id"],
                                                    decision["proposed"], decision["flag_id"])
                pending.pop(decision["fingerprint"], None)
    return pending, decided


# =============================================================================================
# 3. Reconciliation — proposals only
# =============================================================================================
def reconcile(inventory: dict, candidates: list, prior_log=(), config: MatcherConfig = DEFAULT_CONFIG,
              run_label: str = "") -> dict:
    """Classify every candidate against ``inventory``. Returns a run record of proposals.

    Never mutates ``inventory``. ``prior_log`` suppresses anything already proposed
    against this same inventory, or already decided, so a repeated intake adds nothing."""
    config.validate()
    index = InventoryIndex(inventory)
    inventory_sha = content_sha256(inventory)
    pending, decided = _log_state(list(prior_log))
    if not isinstance(candidates, list):
        raise ValueError("candidates must be a list")
    seen_ids, in_intake, results, new_sigs = set(), {}, [], []
    for candidate in candidates:
        validate_candidate(candidate)
        if candidate["candidate_id"] in seen_ids:
            raise ValueError(f"duplicate candidate_id {candidate['candidate_id']}")
        seen_ids.add(candidate["candidate_id"])
        source = candidate["source"]
        check = verify_quote(candidate["quote"], candidate["source_text"])
        fp = fingerprint(source["source_id"], candidate["quote"])
        result = {
            "candidate_id": candidate["candidate_id"],
            "source": {k: source.get(k, "") for k in ("source_id", "issuer", "title", "published")},
            "typology": candidate.get("typology", "") or "",
            "quote": normalize_quote(candidate["quote"]),
            "quote_sha256": quote_sha256(candidate["quote"]),
            "source_text_sha256": provenance.sha256_text(candidate["source_text"]),
            "fingerprint": fp,
            "quote_check": check.reason,
            "classification": REJECTED, "disposition": NO_ACTION, "matched_flag_id": "",
            "proposal_id": "", "reasons": [], "evidence": {}, "compared": [],
        }
        results.append(result)
        if not check.verified:
            result["reasons"] = ["QUOTE_" + check.reason]
            continue
        if fp in index.fingerprints:
            result.update(classification=DUPLICATE, matched_flag_id=index.fingerprints[fp],
                          reasons=["SAME_SOURCE_SAME_QUOTE"])
            continue
        # Already in front of a reviewer, or already decided: say so and propose nothing.
        if fp in in_intake:
            first = in_intake[fp]
            result.update(classification=first["classification"], disposition=SUPPRESSED,
                          matched_flag_id=first["matched_flag_id"], proposal_id=first["proposal_id"],
                          reasons=["REPEATED_IN_INTAKE"])
            continue
        if fp in decided:
            verdict, proposal_id, proposed, flag_id = decided[fp]
            result.update(classification=proposed, disposition=SUPPRESSED, matched_flag_id=flag_id,
                          proposal_id=proposal_id, reasons=["ALREADY_DECIDED_" + verdict])
            continue
        if fp in pending and pending[fp][0] == inventory_sha:
            result.update(classification=pending[fp][2], disposition=SUPPRESSED,
                          matched_flag_id=pending[fp][3], proposal_id=pending[fp][1],
                          reasons=["ALREADY_PENDING"])
            continue
        sig = signature(candidate["quote"])
        evidence = index.analyse(sig, config.top_k)
        outcome, matched, reasons, decisive = decide(evidence, config)
        result.update(classification=VARIANT if outcome == "MERGE" else outcome,
                      matched_flag_id=matched, reasons=reasons,
                      evidence=index.explain(sig, decisive) if decisive else {},
                      compared=[{k: v for k, v in ev.items() if k not in ("_at", "wording")}
                                for ev in evidence],
                      disposition=PROPOSED,
                      proposal_id="P-" + provenance.sha256_text(fp + inventory_sha)[:16])
        in_intake[fp] = result
        if result["classification"] == NEW:
            new_sigs.append((result, sig))
    _batch_peers(new_sigs, config)
    counts = {}
    for result in results:
        key = result["classification"] if result["disposition"] != SUPPRESSED else SUPPRESSED
        counts[key] = counts.get(key, 0) + 1
    body = {
        "schema": RUN_SCHEMA, "run_label": run_label, "inventory_sha256": inventory_sha,
        "inventory_version": inventory["version"],
        "intake_sha256": provenance.sha256_json(candidates),
        "config": asdict(config), "counts": dict(sorted(counts.items())), "results": results,
    }
    body["run_id"] = "RUN-" + provenance.sha256_json(
        {k: body[k] for k in ("inventory_sha256", "intake_sha256", "config", "counts")}
        | {"proposals": [r["proposal_id"] for r in results if r["disposition"] == PROPOSED]})[:16]
    return body


def _batch_peers(new_sigs, config):
    """Two NEW proposals in one intake may be the same new red flag. The engine does not
    merge them — neither is in the inventory — but it tells the reviewer."""
    if len(new_sigs) < 2:
        return
    index = WordingIndex([(result["proposal_id"], "intake", sig) for result, sig in new_sigs])
    for result, sig in new_sigs:
        peers = []
        for ev in index.analyse(sig, config.top_k):
            if ev["flag_id"] != result["proposal_id"] and merge_eligible(ev, config):
                peers.append(ev["flag_id"])
        result["batch_peers"] = sorted(set(peers))


def new_proposals(run: dict) -> list:
    """The results that ask a reviewer for a decision."""
    return [r for r in run["results"] if r["disposition"] == PROPOSED]


def reconcile_log_payload(run: dict) -> dict:
    """What the run log keeps: what was read, what was proposed, with content hashes."""
    sources = sorted({(r["source"]["source_id"], r["source_text_sha256"]) for r in run["results"]})
    return {
        "kind": "RECONCILE", "run_id": run["run_id"], "run_label": run["run_label"],
        "inventory_sha256": run["inventory_sha256"], "inventory_version": run["inventory_version"],
        "intake_sha256": run["intake_sha256"], "config": run["config"], "counts": run["counts"],
        "read": {"candidates": len(run["results"]),
                 "sources": [{"source_id": s, "source_text_sha256": h} for s, h in sources]},
        "results": [{k: r[k] for k in ("candidate_id", "fingerprint", "quote_sha256", "quote_check",
                                       "classification", "disposition", "matched_flag_id",
                                       "proposal_id", "reasons")} for r in run["results"]],
    }


# =============================================================================================
# 4. Approval — the only path that changes an inventory
# =============================================================================================
def validate_approval(approval: dict) -> dict:
    if not isinstance(approval, dict):
        raise ValueError("an approval record must be an object")
    _require_text(approval.get("approval_id"), "approval_id")
    reviewer = approval.get("reviewer")
    if not isinstance(reviewer, str) or reviewer.strip().casefold() in NON_PERSON_REVIEWERS \
            or len(reviewer.strip()) < 3:
        raise ValueError("an approval needs a named reviewer; a blank or placeholder name is refused")
    if not isinstance(approval.get("decided"), str) or not _ISO_DATE.match(approval["decided"]):
        raise ValueError("approval.decided must be an ISO date (YYYY-MM-DD)")
    _require_text(approval.get("run_id"), "approval.run_id")
    _require_text(approval.get("inventory_sha256"), "approval.inventory_sha256")
    decisions = approval.get("decisions")
    if not isinstance(decisions, list) or not decisions:
        raise ValueError("an approval must carry at least one decision")
    seen = set()
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("each decision must be an object")
        proposal_id = _require_text(decision.get("proposal_id"), "decision.proposal_id")
        if proposal_id in seen:
            raise ValueError(f"proposal {proposal_id} is decided twice")
        seen.add(proposal_id)
        validation.canonical_choice(decision.get("decision"), DECISIONS, "decision")
    return approval


def apply_approval(inventory: dict, run: dict, approval: dict):
    """Apply a reviewer's decisions. Returns (new_inventory, log_payload); the input
    inventory is not modified. Raises ValueError — and changes nothing — if the approval
    is unnamed, stale, refers to another run, or asks for something the proposals do not
    support (for example ACCEPT on a REVIEW proposal, which has no default action)."""
    validate_inventory(inventory)
    validate_approval(approval)
    before = content_sha256(inventory)
    if approval["run_id"] != run["run_id"]:
        raise ValueError("approval refers to a different run")
    if approval["inventory_sha256"] != before or run["inventory_sha256"] != before:
        raise ValueError("stale approval: the inventory changed since these proposals were made")
    proposals = {r["proposal_id"]: r for r in new_proposals(run)}
    updated = _copy(inventory)
    by_id = {entry["flag_id"]: entry for entry in updated["entries"]}
    next_number = max([int(flag_id[3:]) for flag_id in by_id] or [0]) + 1
    stamp = {k: approval[k] for k in ("approval_id", "reviewer", "decided")}
    stamp["run_id"] = run["run_id"]
    logged, mutated = [], False
    for decision in approval["decisions"]:
        proposal = proposals.get(decision["proposal_id"])
        if proposal is None:
            raise ValueError(f"{decision['proposal_id']} is not an open proposal of this run")
        verdict = validation.canonical_choice(decision["decision"], DECISIONS, "decision")
        action, target = verdict, ""
        if action == "ACCEPT":
            if proposal["classification"] == VARIANT:
                action, target = "ATTACH", proposal["matched_flag_id"]
            elif proposal["classification"] == NEW:
                action = "CREATE"
            else:
                raise ValueError(f"{proposal['proposal_id']} is a REVIEW proposal: decide ATTACH, "
                                 "CREATE or REJECT explicitly")
        elif action == "ATTACH":
            target = decision.get("flag_id", "")
        source = dict(proposal["source"], quote=proposal["quote"],
                      added=dict(stamp, proposal_id=proposal["proposal_id"]))
        if action == "ATTACH":
            if target not in by_id:
                raise ValueError(f"{proposal['proposal_id']}: ATTACH needs an existing flag_id")
            by_id[target]["sources"].append(source)
            mutated = True
        elif action == "CREATE":
            target = "RF-%06d" % next_number
            next_number += 1
            entry = {"flag_id": target, "statement": proposal["quote"],
                     "typology": proposal["typology"] or "UNCLASSIFIED", "status": "ACTIVE",
                     "origin": dict(stamp, kind="approval", proposal_id=proposal["proposal_id"]),
                     "sources": [source]}
            updated["entries"].append(entry)
            by_id[target] = entry
            mutated = True
        logged.append({"proposal_id": proposal["proposal_id"], "candidate_id": proposal["candidate_id"],
                       "fingerprint": proposal["fingerprint"], "quote_sha256": proposal["quote_sha256"],
                       "proposed": proposal["classification"], "decision": verdict,
                       "action": action, "flag_id": target, "note": decision.get("note", "")})
    if mutated:
        updated["version"] = inventory["version"] + 1
    decided_ids = {d["proposal_id"] for d in logged}
    payload = {
        "kind": "APPROVAL", "approval_id": approval["approval_id"], "reviewer": approval["reviewer"],
        "decided": approval["decided"], "run_id": run["run_id"],
        "inventory_sha256_before": before, "inventory_sha256_after": content_sha256(updated),
        "inventory_version_after": updated["version"], "decisions": logged,
        "left_pending": sorted(p for p in proposals if p not in decided_ids),
    }
    return updated, payload


# =============================================================================================
# Second mode — regulatory horizon scanning
# =============================================================================================
def strict_text(text: str) -> str:
    """Horizon equality: case, whitespace and typographic quote marks only. Punctuation
    and digits are kept, so 4.2 million never equals 42 million."""
    return normalize_quote(text).casefold()


def _authority_key(name: str) -> str:
    return " ".join(name.casefold().split())


def _similarity(a: Signature, b: Signature) -> float:
    left = set(a.terms) | {"#" + n for n in a.numbers}
    right = set(b.terms) | {"#" + n for n in b.numbers}
    union = left | right
    return round(len(left & right) / len(union), 4) if union else 1.0


def validate_item(item: dict) -> dict:
    if not isinstance(item, dict):
        raise ValueError("a horizon item must be an object")
    for name in ("item_id", "authority", "title", "summary"):
        _require_text(item.get(name), name)
    validation.canonical_choice(item.get("development_type"), HORIZON_TYPES, "development_type")
    for name in ("reference", "stage", "key_date"):
        if not isinstance(item.get(name, ""), str):
            raise ValueError(f"{item['item_id']}: {name} must be a string")
    if item.get("key_date") and not _ISO_DATE.match(item["key_date"]):
        raise ValueError(f"{item['item_id']}: key_date must be YYYY-MM-DD or blank")
    return item


def empty_horizon_log() -> dict:
    return {"schema": HORIZON_LOG_SCHEMA, "matters": [], "scans": []}


def horizon_scan(prior_log, items: list, scan_date: str, config: MatcherConfig = DEFAULT_CONFIG):
    """Reconcile one scan against the log of prior matters. Returns (report, new_log);
    the prior log is not modified.

    UNCHANGED is returned only when the item is linked to a prior matter AND its title,
    summary, type, stage and key date are equal to what was last recorded. Any other
    linked item is UPDATED, with the changed fields and the class of text change."""
    config.validate()
    if not isinstance(scan_date, str) or not _ISO_DATE.match(scan_date):
        raise ValueError("scan_date must be YYYY-MM-DD")
    log = _copy(prior_log) if prior_log else empty_horizon_log()
    if log.get("schema") != HORIZON_LOG_SCHEMA:
        raise ValueError(f"horizon log schema must be {HORIZON_LOG_SCHEMA}")
    if log["scans"] and scan_date < log["scans"][-1]["scan_date"]:
        raise ValueError("scan_date precedes the last recorded scan")
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    before_sha = content_sha256(log)
    matters = log["matters"]
    by_reference, by_text, per_authority = {}, {}, {}
    for at, matter in enumerate(matters):
        authority = _authority_key(matter["authority"])
        if matter["reference"]:
            by_reference.setdefault((authority, matter["reference"].strip().casefold()), []).append(at)
        by_text.setdefault((authority, strict_text(matter["title"]), strict_text(matter["summary"])),
                           []).append(at)
        per_authority.setdefault(authority, []).append(
            (at, "last", signature(matter["title"] + ". " + matter["summary"])))
    indexes = {a: WordingIndex(w) for a, w in per_authority.items()}
    linked, dispositions, seen_ids = set(), [], set()
    next_number = len(matters) + 1
    for item in items:
        validate_item(item)
        item_type = validation.canonical_choice(item["development_type"], HORIZON_TYPES,
                                                "development_type")
        if item["item_id"] in seen_ids:
            raise ValueError(f"duplicate item_id {item['item_id']}")
        seen_ids.add(item["item_id"])
        authority = _authority_key(item["authority"])
        reference = item.get("reference", "").strip()
        sig = signature(item["title"] + ". " + item["summary"])
        at, basis, possible = None, "", None

        def compatible(index_at):
            other = matters[index_at]["reference"].strip()
            return not (reference and other and reference.casefold() != other.casefold())

        same_text = by_text.get((authority, strict_text(item["title"]), strict_text(item["summary"])), [])
        if reference and (authority, reference.casefold()) in by_reference:
            # Normally one matter per reference. Where an earlier scan carried two items
            # under one reference, prefer the unlinked matter with this exact text.
            holders = by_reference[(authority, reference.casefold())]
            free = [m for m in holders if m not in linked]
            at = next((m for m in free if m in same_text), free[0] if free else holders[0])
            basis = "REFERENCE"
        else:
            exact = [m for m in same_text if compatible(m) and m not in linked]
            if exact:
                at, basis = exact[0], "EXACT_TEXT"
            elif authority in indexes:
                evidence = [ev for ev in indexes[authority].analyse(sig, config.top_k)
                            if compatible(ev["flag_id"])]
                outcome, matched, _reasons, _decisive = decide(evidence, config)
                if outcome == "MERGE":
                    at, basis = matched, "TEXT_MATCH"
                elif outcome == REVIEW:
                    possible = matched
        if at is not None and at in linked:
            possible, at = at, None
            basis = "SECOND_ITEM_FOR_MATTER"
        record = {"item_id": item["item_id"], "link_basis": basis, "changes": [], "change_classes": [],
                  "text_similarity": None, "possible_matter_id": ""}
        if at is None:
            matter = {
                "matter_id": "RD-%06d" % next_number, "authority": item["authority"],
                "jurisdiction": item.get("jurisdiction", ""), "reference": reference,
                "development_type": item_type, "title": item["title"],
                "summary": item["summary"], "stage": item.get("stage", ""),
                "key_date": item.get("key_date", ""), "first_seen": scan_date, "last_seen": scan_date,
                "last_changed": scan_date, "missed_scans": 0, "unchanged_scans": 0,
                "status": REVIEW if possible is not None else NEW, "link_review": "",
                "history": [],
            }
            next_number += 1
            if possible is not None:
                matter["link_review"] = matters[possible]["matter_id"]
                record["possible_matter_id"] = matters[possible]["matter_id"]
            matter["history"].append({"scan_date": scan_date, "status": matter["status"],
                                      "item_id": item["item_id"], "changes": []})
            matters.append(matter)
            linked.add(len(matters) - 1)
            record.update(matter_id=matter["matter_id"], status=matter["status"])
            dispositions.append(record)
            continue
        linked.add(at)
        matter = matters[at]
        changes, classes = [], []
        for name in ("development_type", "stage", "key_date"):
            value = item_type if name == "development_type" else (item.get(name, "") or "")
            if value != matter[name]:        # a field that goes blank is a change too
                changes.append({"field": name, "before": matter[name], "after": value})
        if changes:
            classes.append("FIELD")
        prior_sig = signature(matter["title"] + ". " + matter["summary"])
        record["text_similarity"] = _similarity(sig, prior_sig)
        if (strict_text(item["title"]) != strict_text(matter["title"])
                or strict_text(item["summary"]) != strict_text(matter["summary"])):
            if sig.stream == prior_sig.stream:
                classes.append("WORDING")       # same canonical form; surface wording only
            elif sig.terms == prior_sig.terms and sig.numbers == prior_sig.numbers:
                classes.append("REARRANGED")    # same terms and numbers, different order
            else:
                classes.append("CONTENT")       # terms or numbers differ
            changes.append({"field": "text", "before": provenance.sha256_text(
                strict_text(matter["title"]) + "\n" + strict_text(matter["summary"])),
                "after": provenance.sha256_text(
                    strict_text(item["title"]) + "\n" + strict_text(item["summary"]))})
        if matter["missed_scans"] and not changes:
            # Absent from the previous scan and back: the reader is told, even when the
            # text equals what was last recorded. UNCHANGED means seen last time, and equal.
            classes.append("REAPPEARED")
            changes.append({"field": "presence", "before": "NOT_SEEN x%d" % matter["missed_scans"],
                            "after": "SEEN"})
        matter["last_seen"] = scan_date
        matter["missed_scans"] = 0
        if not matter["reference"] and reference:
            matter["reference"] = reference
        if changes:
            matter["previous"] = {"title": matter["title"], "summary": matter["summary"],
                                  "stage": matter["stage"], "key_date": matter["key_date"]}
            matter.update(title=item["title"], summary=item["summary"], status="UPDATED",
                          last_changed=scan_date, unchanged_scans=0)
            for change in changes:
                if change["field"] != "text":
                    matter[change["field"]] = change["after"]
            matter["history"].append({"scan_date": scan_date, "status": "UPDATED",
                                      "item_id": item["item_id"], "change_classes": classes,
                                      "changes": changes})
        else:
            matter["status"] = "UNCHANGED"
            matter["unchanged_scans"] += 1
        record.update(matter_id=matter["matter_id"], status=matter["status"], changes=changes,
                      change_classes=classes)
        dispositions.append(record)
    for at, matter in enumerate(matters):
        if at not in linked:
            matter["status"] = "NOT_SEEN"
            matter["missed_scans"] += 1
    counts = {"NEW": 0, "UPDATED": 0, "UNCHANGED": 0, "REVIEW": 0}
    for record in dispositions:
        counts[record["status"]] += 1
    counts["NOT_SEEN"] = sum(1 for m in matters if m["status"] == "NOT_SEEN")
    titles = {m["matter_id"]: m for m in matters}
    changed = [dict(record, title=titles[record["matter_id"]]["title"],
                    authority=titles[record["matter_id"]]["authority"])
               for record in dispositions if record["status"] != "UNCHANGED"]
    append_entry(log["scans"], {"scan_date": scan_date, "items_read": len(items),
                                "items_sha256": provenance.sha256_json(items), "counts": counts,
                                "log_sha256_before": before_sha})
    report = {"schema": HORIZON_REPORT_SCHEMA, "scan_date": scan_date, "counts": counts,
              "changed": changed, "carried_forward": {"UNCHANGED": counts["UNCHANGED"],
                                                      "NOT_SEEN": counts["NOT_SEEN"]},
              "dispositions": dispositions}
    return report, log


# =============================================================================================
# File-level commands
# =============================================================================================
def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, obj):
    with open(path, "wb") as handle:
        handle.write(canonical_bytes(obj))


def read_log(path) -> list:
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def append_log(path, entries, payload) -> dict:
    entry = append_entry(entries, payload)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(provenance.canonical_json(entry) + "\n")
    return entry


def reconcile_files(inventory_path, candidates_path, log_path, out_path, run_label="",
                    config: MatcherConfig = DEFAULT_CONFIG) -> dict:
    """Read an inventory and an intake, write proposals, append to the log. The inventory
    file is opened read-only and is never written."""
    inventory = read_json(inventory_path)
    intake = read_json(candidates_path)
    candidates = intake["candidates"] if isinstance(intake, dict) else intake
    log = read_log(log_path)
    if not verify_chain(log):
        raise ValueError("run log failed hash-chain verification; refusing to append")
    run = reconcile(inventory, candidates, prior_log=log, config=config, run_label=run_label)
    write_json(out_path, run)
    append_log(log_path, log, reconcile_log_payload(run))
    return run


def apply_files(inventory_path, proposals_path, approval_path, log_path, out_path=None) -> dict:
    inventory = read_json(inventory_path)
    log = read_log(log_path)
    if not verify_chain(log):
        raise ValueError("run log failed hash-chain verification; refusing to apply")
    updated, payload = apply_approval(inventory, read_json(proposals_path), read_json(approval_path))
    write_json(out_path or inventory_path, updated)
    append_log(log_path, log, payload)
    return payload


def horizon_files(log_path, items_path, scan_date, report_path) -> dict:
    prior = read_json(log_path) if os.path.exists(log_path) else None
    scan = read_json(items_path)
    if isinstance(scan, dict) and "scans" in scan:      # a file of several dated scans
        dated = [one for one in scan["scans"] if one.get("scan_date") == scan_date]
        if len(dated) != 1:
            raise ValueError(f"{items_path} holds no single scan dated {scan_date}")
        scan = dated[0]
    items = scan["items"] if isinstance(scan, dict) else scan
    report, log = horizon_scan(prior, items, scan_date)
    write_json(report_path, report)
    write_json(log_path, log)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Red-flag inventory engine")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("reconcile", help="classify an intake; write proposals; never touch the inventory")
    r.add_argument("--inventory", required=True)
    r.add_argument("--candidates", required=True)
    r.add_argument("--log", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--label", default="")
    a = sub.add_parser("apply", help="apply a named reviewer's approval record")
    a.add_argument("--inventory", required=True)
    a.add_argument("--proposals", required=True)
    a.add_argument("--approval", required=True)
    a.add_argument("--log", required=True)
    a.add_argument("--out", default=None)
    h = sub.add_parser("horizon", help="reconcile one regulatory scan against the prior log")
    h.add_argument("--log", required=True)
    h.add_argument("--items", required=True)
    h.add_argument("--scan-date", required=True)
    h.add_argument("--out", required=True)
    v = sub.add_parser("verify-log", help="check the run log's hash chain")
    v.add_argument("--log", required=True)
    args = ap.parse_args(argv)
    if args.command == "reconcile":
        run = reconcile_files(args.inventory, args.candidates, args.log, args.out, args.label)
        print("%s  %s  new proposals: %d" % (run["run_id"], json.dumps(run["counts"], sort_keys=True),
                                             len(new_proposals(run))))
    elif args.command == "apply":
        payload = apply_files(args.inventory, args.proposals, args.approval, args.log, args.out)
        print("applied %s by %s: %d decisions, inventory version %d" % (
            payload["approval_id"], payload["reviewer"], len(payload["decisions"]),
            payload["inventory_version_after"]))
    elif args.command == "horizon":
        report = horizon_files(args.log, args.items, args.scan_date, args.out)
        print("%s  %s" % (report["scan_date"], json.dumps(report["counts"], sort_keys=True)))
    else:
        ok = verify_chain(read_log(args.log))
        print("run log chain: %s" % ("VERIFIED" if ok else "BROKEN"))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
