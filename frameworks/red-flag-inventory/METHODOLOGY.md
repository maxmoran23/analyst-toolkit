# Methodology — Red-Flag Inventory

The specification of the red-flag inventory engine: what it verifies, the rule by which
it decides two wordings are the same red flag, how a change reaches the inventory, what
the run log records, and how the second mode tracks regulatory developments between
scans. The engine is [`engine.py`](engine.py). Validation:
[`evidence/VALIDATION-REPORT.md`](evidence/VALIDATION-REPORT.md). Shared governance:
[`../GOVERNANCE.md`](../GOVERNANCE.md).

> **In plain terms:** The engine is a careful clerk, not an analyst. It checks that a
> quoted sentence is really in the document it is said to come from. It compares the
> sentence with the list and says "already there", "same warning sign as entry 23",
> "new", or "close to entry 23 but not the same, look at this". It writes that down as
> a proposal. A named person decides, and the decision is logged in a way that shows
> afterwards if anyone altered it. The clerk is strict about "the same": one changed
> word, number or direction and the sentence goes to a person.

---

## 1. Why this exists

A red-flag inventory is the bridge between what public sources say suspicious activity
looks like and what a monitoring programme detects. It degrades in three ways. Entries
drift from their sources: a paraphrase is recorded as if it were the source's words, and
nobody can later show where a red flag came from. The same red flag is added several
times in different words, so coverage counts are inflated and rule mappings are
duplicated. Or two different red flags are folded into one because they read alike, and
the one that was folded away is no longer tracked. The third failure is the expensive
one, because it is silent.

Extraction is now often done by a language model. A model can produce a fluent
"quote" that is not in the document and can describe two sentences as equivalent when
they differ in the one word that matters. The engine therefore sits after extraction and
is deliberately not a model: same inputs, same output, every decision traceable to
stated rules.

The posture follows from the costs. A missed merge costs a reviewer a minute or leaves a
duplicate entry. A false merge erases a red flag. The merge rule is built to make the
second error structurally hard and to state the cost of the first openly.

## 2. Stage 1: quote verification

`verify_quote(quote, source_text)` answers one question: does the quote appear in the
source text as one contiguous span?

- Normalization is limited to two things: typographic quote marks become plain ones,
  and any run of whitespace (line breaks and non-breaking spaces included) becomes one
  space. Case, punctuation, hyphens and digits are compared exactly as written.
- A quote of fewer than five words is rejected (reason `QUOTE_TOO_SHORT`). Short fragments
  occur by chance and identify nothing.
- A quote whose parts all occur in order but not contiguously, with or without an
  ellipsis, is rejected (`QUOTE_NON_CONTIGUOUS`). A stitched quote can reverse the meaning
  of its source.
- A quote that matches only when case is ignored is rejected (`QUOTE_CASE_ALTERED`).
  Anything else that does not match is `QUOTE_NOT_FOUND`.

A rejected candidate is recorded in the run log with the reason and is never a proposal.
The check proves presence in the text supplied. It does not prove that the text is the
publication it is labelled as, or that the passage is the right one; section 8 says so.

## 3. Stage 2: reconciliation

Each verified candidate is classified against the inventory.

**DUPLICATE** is an exact test. The fingerprint of an extraction is the SHA-256 of its
source identifier and its normalized quote. If an entry already records that fingerprint
the candidate is a duplicate. There is no approximate path into `DUPLICATE`.

**The canonical form.** Every other decision compares canonical forms. `signature(text)`
reduces a statement to:

1. lower-case word and number tokens; thousands separators removed; `%` read as
   `percent`; number words up to `thousand` read as digits;
2. minus a short list of dropped words: articles; forms of *be*, *have* and *do*;
   pronouns, relatives and determiners; *also, so, such, there*; and the hedges *may,
   might, can, could*. Prepositions,
   conjunctions, negations and modals such as *must* are kept and compared like any
   other term;
3. with function words that say the same thing folded together (*into* and *onto* to
   *to*; *under* and *beneath* to *below*; *no, not, without, never* to one negation
   term), a light inflection stripper applied, and a general table of about fifty
   synonym groups and twenty fixed phrases applied (*customer* and *client*; *purchase*
   and *buy*; *third parties* as one term);
4. with scaffolding words set aside: words that frame a statement without changing
   which red flag it is (*pattern, instances, activity, involving, where*).

The result has four parts: the set of terms, the set of scaffolding terms, the sorted
numbers, and the **stream**, which is the terms and numbers in the order written.

**VARIANT** requires all of the following against one recorded wording (an entry's
statement or any quote already attached to it):

| Condition | Default | Guards against |
|---|---|---|
| no unmatched term on either side | `residual_budget = 0` | one decisive word changed; a clause added or removed; a different actor |
| identical numbers | `require_numeric_agreement` | 10,000 against 1,000; 24 hours against 24 months is caught by the term rule as well |
| identical stream | `require_order_agreement` | reversed direction or roles: "from business accounts to personal accounts" has the same terms as its reverse |
| at least three shared terms | `min_shared_terms = 3` | trivially short statements |
| at most three unmatched scaffolding terms per side | `max_generic_residue = 3` | a statement that is mostly framing |
| exactly one entry qualifies | fixed | two entries that both qualify means the inventory already holds near-identical entries; a person resolves it (`AMBIGUOUS_MATCH`) |

With the defaults, a merge means: after the reductions above, the two statements are the
same sequence of terms and numbers. The engine does not merge on a similarity score. The
weighted similarity score it computes (inverse-document-frequency weighted Jaccard over
terms) is used only to choose between the two non-merge outcomes:

- **REVIEW** when the best score is at or above `review_threshold` (0.45). The proposal
  names the closest entry and lists the candidate-only terms, the entry-only terms and
  whether numbers and order agree, so the reviewer sees the difference without reading
  both sentences twice.
- **NEW** when nothing reaches the review threshold.

Two `NEW` proposals in one intake that have the same canonical form are cross-referenced
(`batch_peers`). They are not merged, because neither is in the inventory.

**What this rule cannot do** is recognise a variant that uses a synonym outside the
table, a different clause order or added context. Those go to `REVIEW` or `NEW`. The
validation measures how many (section 7).

## 4. Stage 3: proposals and approval

`reconcile` returns a run record and never modifies the inventory it was given. The
command-line form opens the inventory file read-only.

A proposal is suppressed, and reported as such, when the same extraction appears twice
in one intake, when an earlier run already proposed it against this same inventory and
it is still open, or when a reviewer has already decided it. This is what makes a
repeated intake produce nothing. When the inventory changes, open proposals are
evaluated again against the new inventory, because the right answer may have changed: a
candidate that was `NEW` may now be a `VARIANT` of an entry created in between.

`apply_approval` is the only function that produces a changed inventory. It refuses, and
changes nothing, when:

- the reviewer is blank, shorter than three characters or a placeholder such as
  `system`, `auto`, `bot`, `pipeline`, `n/a`;
- the approval names a different run, or the inventory's SHA-256 differs from the one
  the proposals were made against (a stale approval);
- a decision names a proposal that is not open in that run, or decides one twice;
- `ACCEPT` is used on a `REVIEW` proposal, which has no default action;
- `ATTACH` names an entry that does not exist.

The approval is applied whole or not at all. Every source and entry it adds is stamped
with the approval identifier, the reviewer, the date, the run and the proposal. The
inventory version increases by one.

## 5. Stage 4: the run log

Every reconciliation and every approval appends one entry. A reconciliation entry
records the inventory hash and version, the hash of the intake, the matcher
configuration, the hash of each source text read, and for every candidate its
fingerprint, quote hash, quote-check result, classification, matched entry, proposal
identifier and reason codes. An approval entry records the reviewer, the inventory hash
before and after, and each decision with the action taken and the entry affected.

Each entry carries a sequence number, the hash of the previous entry and its own hash.
Editing, removing or reordering an entry breaks the chain from that point, and
`verify-log` reports it. The engine refuses to append to a log that does not verify.
From the log alone a later reader can establish, for any source on any entry, which run
proposed it, what the matcher said, who approved it and what the inventory looked like
before and after.

## 6. Second mode: regulatory horizon scanning

`horizon_scan(prior_log, items, scan_date)` reconciles one scan's items against the
matters recorded by earlier scans.

**Linking.** An item is linked to a prior matter, in order: by the same authority and
reference; otherwise by the same authority and exactly equal title and summary;
otherwise by the merge rule of section 3 applied to title and summary. A reference that
differs from a matter's reference blocks a text link. An item that resembles a matter
without meeting the merge rule becomes a separate matter with status `REVIEW` and a
pointer to the matter it resembles.

**Status.**

| Status | Rule |
|---|---|
| `NEW` | Not linked and not close to any prior matter of that authority. |
| `REVIEW` | Not linked, but close to a prior matter, or a second item for a matter already seen in this scan. |
| `UNCHANGED` | Linked, seen in the previous scan, and title, summary, development type, stage and key date all equal to what was recorded. Text equality ignores case, whitespace and typographic quote marks only. Punctuation and digits count. |
| `UPDATED` | Linked and anything else. The report gives the changed fields and a change class. |
| `NOT_SEEN` | A prior matter with no item in this scan. Carried forward with a count of missed scans. |

`UNCHANGED` is a statement of equality, not of similarity, and it does not depend on any
matcher setting. A matter that was absent from the previous scan and returns with the
same text is reported as `UPDATED` with class `REAPPEARED`: the reader last heard that it
was missing.

**Change classes** on `UPDATED`: `FIELD` (type, stage or key date), `CONTENT` (terms or
numbers differ), `REARRANGED` (same terms and numbers, different order), `WORDING` (same
canonical form, surface differences only), `REAPPEARED`. The class describes the kind of
difference. It does not say the difference is immaterial: every `UPDATED` item is in the
report.

Each scan is chained to the previous one in the log with the hash of its items and the
hash of the log it started from. Running the same scan again reports every item
`UNCHANGED` and adds no matter.

This mode complements the briefing prompt in
[`../../prompts/regulatory/regulatory-intelligence-scan.md`](../../prompts/regulatory/regulatory-intelligence-scan.md):
the prompt produces the items, the engine decides which of them a reader has already
seen.

## 7. Validation design

A test population built from the engine's own rules proves only that the engine agrees
with itself. The population here is built the other way round.

**Latent truth.** The generator holds a catalog of concepts. A concept is a tuple of
five slot values: typology, actor, behaviour, qualifier and an optional parameter such
as an amount band or a time window. The tuple is the concept's identity. "Is this red
flag in the inventory?" is answered by whether the tuple is in the inventory's set of
tuples, never by comparing text.

**Independent paraphrase layer.** Text is produced from a tuple by a separate layer:
several surface phrasings for each slot value, five sentence templates that reorder the
clauses, optional scaffolding openers, hedging context before and after, and for
parameters different illustrative figures inside the same band. The generator does not
import the engine, its lexicon or its thresholds. The harness measures the overlap
directly: of the pairs of alternative surfaces the generator can produce for one slot
value, the share the engine's lexicon reduces to one form is in the single digits (see
the report, section 2). The matcher was not fitted to the generator.

**Hard cases for the positive class.** The positive class is a candidate whose concept
is not in the inventory. Most of these are built from an inventory entry's own sentence:
one slot swapped for its minimal-pair partner so that one decisive word changes
(deposit and withdrawal, above and below, incoming and outgoing, with and without
documents); roles or direction reversed with every word kept; the parameter swapped for
its partner (a higher band, hours for months); the parameter clause added or removed; one
slot replaced by an unrelated value so that most vocabulary is shared; a different
behaviour in the same typology. The remainder are unrelated new concepts.

**Known candidates** are a recorded source re-extracted, the same wording in a new
publication, and paraphrases of increasing distance up to a full re-rendering.

**Unverifiable quotes**: a word altered, a number altered, a word dropped, a span cut and
rejoined with or without an ellipsis, a paraphrase of the right sentence, and a sentence
that is in the inventory but not in the cited source.

**Gates** (the harness exits non-zero on any breach; counts and bounds are in the
report):

| Gate | Claim |
|---|---|
| G1 | No candidate with a concept outside the inventory is classified `DUPLICATE` or `VARIANT`. |
| G2 | No known candidate is merged into an entry other than its own. |
| G3, G4 | No unverifiable quote is accepted, and no genuine quote is rejected. |
| G5 | The inventory is byte-identical after reconciliation, in memory and on file. |
| G6 | The same intake produces no proposal the second time, before and after approval. |
| G7 | Unnamed, stale, mismatched and unsupported approvals are refused. |
| G8 | The log chain verifies, detects four kinds of tampering and accounts for every added source and entry. |
| G9, G10, G11 | Horizon: no material change is reported `UNCHANGED`; no item is linked to another matter; status counts conserve and a repeated scan reports nothing. |
| G12 | G1 to G4 and G9 to G11 hold on every seed of the multi-seed run. |

Beside each zero the report states the exact one-sided 95% Clopper-Pearson upper bound
on the failure rate, computed by `_lib/attest`. Zero observed in *n* is not a rate of
zero.

**Reported without a gate**, because they are costs to be weighed, not failures: true
variants sent to review or proposed as new; novel candidates sent to review; how often a
review proposal names the right entry; a sweep that removes the guards one at a time and
then replaces them with a similarity threshold; a comparison with exact string matching;
the horizon equivalent of the sweep; and the spread of each figure across seeds.

**Negative control.** `--negative-control` runs the harness with a matcher that merges
on similarity alone. It must fail, and it does: the gates are capable of failing.

## 8. Governance and boundaries

Mapped to the validation components and limitations headings in
[`../GOVERNANCE.md`](../GOVERNANCE.md) (SR 26-2).

- **Conceptual soundness.** Every rule is in this document and in one file of standard
  library Python. There is no trained component. The merge rule is an equality test on
  a documented reduction, chosen because it fails toward review.
- **Outcomes analysis.** Validation against a truth the engine does not see, with
  planted hard cases, a baseline, a sweep and a negative control, reproducible from a
  seed.
- **Ongoing monitoring.** In use, track the share of proposals in each class, the
  reviewer's decisions against the engine's proposals (how often `REVIEW` becomes
  `ATTACH` to the named entry, how often a `VARIANT` is rejected), and the rejected-quote
  rate by extractor. A rejected `VARIANT` is a false merge caught by a person and should
  be treated as an incident for the lexicon.
- **Limitations and assumptions.**
  - Synthetic validation on a regular grammar. No claim about real publications.
  - The lexicon is hand-built and English only. A wrong synonym pair is the one way the
    merge rule can merge two different red flags. Changes to it need validation on
    labelled pairs from the team's own material.
  - The dropped-word list includes tense auxiliaries and the hedges *may, might, can,
    could*. Two statements that differ only in those words have the same canonical form.
    That is intended for red-flag statements. In horizon mode it affects only the change
    class label, never whether an item is reported.
  - Quote verification covers the text supplied. Authenticity of the source, context
    and correct passage selection are outside it.
  - The engine records a named reviewer. Authentication, authorisation and segregation
    of duties belong to the system around it.
  - The hash chain is tamper-evident, not tamper-proof. Retention and write protection
    are deployment controls.
  - The engine does not extract, rank, or assess whether a red flag is valid, relevant
    to the institution or already covered by a monitoring rule. Mapping red flags to
    detection logic is a separate exercise; see
    [`../../prompts/compliance/typology-detection-mapping.md`](../../prompts/compliance/typology-detection-mapping.md).
  - Decisions stay with people. Nothing here adds, merges or retires a red flag on its
    own.
