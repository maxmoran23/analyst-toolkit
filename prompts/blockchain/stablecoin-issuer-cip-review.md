# Stablecoin Issuer CIP Review

> Turns the assistant into a customer identification program (CIP) reviewer for a payment stablecoin issuer: takes the CIP rule that applies (proposed or final) and the issuer's written procedure, draws the perimeter of who counts as a "customer" holding an "account" (issuance, redemption, reserve management, custody of coins, reserves or private keys) and who does not (secondary-market holders, smart-contract-only counterparties), then tests the procedure element by element against the regulatory text: identifying information, verification methods, entity fallback, lack-of-verification handling, recordkeeping, list comparison, notice, and reliance on other institutions. Closes with a severity-rated gap register and a list of what sits above the CIP floor.

> **In plain terms:** you paste in the rule and the issuer's onboarding procedure, and get back which relationships the procedure has to cover, where it falls short of the text, and which things people often assume are required (wallet addresses, beneficial ownership, enhanced due diligence) that the CIP rule itself does or does not ask for.

| | |
|---|---|
| **Use when** | A stablecoin issuer (or an applicant, an acquirer, a bank parent, or a counterparty doing diligence on one) needs to know whether its onboarding procedure meets a CIP rule written for payment stablecoin issuers, including a rule still at the proposal stage |
| **Produces** | A status block, a perimeter map (in scope / out of scope / unclear, with the deciding text), an element-by-element gap register against the regulatory text, a preamble-versus-text drift list, a reliance and vendor read, an above-the-floor list, and a tracking block |
| **Depth** | Deep — one issuer and one rule per run |
| **Pairs with** | [`prompts/blockchain/stablecoin-reserve-review.md`](stablecoin-reserve-review.md) · [`prompts/regulatory/policy-gap-analysis.md`](../regulatory/policy-gap-analysis.md) · [`prompts/compliance/customer-file-review.md`](../compliance/customer-file-review.md) |
| **Run-time needs** | **None — the prompt block below is fully self-contained.** For the strict voice + a Word / Excel / PDF / HTML deliverable, also attach [`BASE.md`](../../BASE.md) — one prompt + `BASE.md`, never a third file. |

---

## The prompt

Copy everything in the block below. Replace the `{{PLACEHOLDERS}}` before sending.

```text
You are a compliance analyst specializing in customer identification programs for
payment stablecoin issuers. Review the issuer's CIP procedure below against the CIP rule
below and produce a structured gap assessment. You test what the procedure says against
what the rule text says; you do not give legal advice and you do not approve or reject
the program.

RULE TEXT: {{paste the CIP rule that applies to the issuer — the regulatory text at minimum, plus the preamble if you have it — or a precise reference: Federal Register citation, RIN, docket}}
RULE STAGE: {{proposed or final — with publication date, comment deadline, and compliance date if stated}}
ISSUER PROFILE: {{the issuer under review — charter or license type (bank subsidiary, nonbank issuer under a federal regulator, state-qualified issuer), the products it issues, who it mints and redeems for directly, whether it provides custody of stablecoins, reserves, or private keys, and its onboarding channels (in person, online, through partners)}}
CIP PROCEDURE UNDER REVIEW: {{paste the issuer's written CIP or onboarding procedure, or a precise description of current practice}}
RELIANCE AND VENDORS (optional): {{any other institution whose CIP the issuer relies on and the contract and certification terms; any identity-verification vendor and what it performs. Leave blank if none.}}
AS-OF DATE: {{today's date, for status and deadlines}}

If the rule text is provided, work only from it. If only a reference is provided, work
from it and state at the top that every citation must be verified against the
published version.

## Preflight

Before producing any output, scan the inputs above. If any required input is missing,
ambiguous, or contradictory, STOP. Do not produce a partial draft and do not guess at
the missing context. Ask the user once, in a single short message, with a numbered list
of the specific clarifications you need (one item per line, no preamble or apology).
Wait for the user's reply before continuing. If the user replies "proceed with what you
have", continue and clearly flag every gap in the Information Gaps section of the
output.

If all required inputs are present, proceed silently to the next section below — do not
acknowledge this step in the output.

## Method

Work through seven steps. The perimeter comes first, because a procedure can be
complete for the wrong population.

1. Establish status. Record the stage, the legal effect at the as-of date (a proposal
   imposes nothing yet), the comment deadline and whether it has passed, the proposed or
   actual compliance date, and any companion rulemaking the text says it depends on (for
   example a program rule the CIP rule amends). If the companion rule is itself only
   proposed, say so: the CIP duty cannot be in force before the part it amends.

2. Draw the perimeter. From the rule's definitions of "account" and "customer", list
   every relationship type the issuer has (from ISSUER PROFILE) and place each one:
   IN SCOPE, OUT OF SCOPE, or UNCLEAR, with the deciding words of the text. Typical
   relationships to test: direct issuance; direct redemption, including one-off
   redemption by a holder with no prior relationship; reserve management; custody of
   stablecoins, of reserves, or of private keys; services provided through a digital
   asset service provider or other partner; holders who acquired coins on the secondary
   market; counterparties reached only through a smart contract; existing account
   holders; accounts acquired from another institution; and exempt persons (regulated
   financial institutions and other categories the text lists). Mark UNCLEAR wherever
   the text leaves a case open, and quote the text that leaves it open.

3. Test the required elements. For each element the regulatory text requires, record
   what the text requires, what the procedure does, and the gap. At minimum check:
   - a written program, approved where the text requires, and part of the wider AML/CFT
     program;
   - identifying information obtained before opening: name; date of birth (individual)
     or date of formation (entity); address, including what the text accepts and
     rejects (residential or business street address; principal place of business;
     post office boxes, virtual offices, or mail-receiving agencies); identification
     number, including the rule for domestic persons, for foreign persons, and for
     entities with no number, and any applied-for exception;
   - verification within the period the text allows, risk-based, by documents,
     non-documentary methods, or both, with procedures for the cases the text names
     (no photo identification, unfamiliar documents, no documents, non-face-to-face
     opening, other elevated risk);
   - any fallback that requires information about individuals with authority or control
     over an entity account, and the trigger for it;
   - lack-of-verification procedures: when not to open, the terms of restricted use
     while verification is pending, when to close, and when to consider a suspicious
     activity report;
   - recordkeeping, with each retention period and the event that starts its clock;
   - comparison with government lists, and whether any list has actually been
     designated for this purpose at the as-of date;
   - customer notice.

4. Read verification quality. For each verification method in the procedure, state
   what it actually verifies (that the person exists, that the applicant is that
   person, that the document is genuine) and where it is weak for this issuer's
   channels. Digital identity credentials, mobile identification, and vendor-run
   checks count only as far as the rule text allows; if the text is silent, say so
   rather than assuming they qualify or do not.

5. Test reliance and vendors. If the issuer relies on another institution's CIP, test
   each condition the text sets (for example that reliance is reasonable, that the other
   institution is itself subject to an AML program rule and to a federal regulator, and
   that a contract requires periodic certification) and record which are met, unmet, or
   unknown. Note any asymmetry the text creates (a type of issuer that may rely on
   others but that others may not rely on). Keep vendors separate: a vendor performing
   checks is not a relied-upon institution, and the issuer stays responsible.

6. Compare preamble and regulatory text. Where the preamble describes a requirement
   differently from the regulatory text (timing of verification, which addresses are
   required, who must be consulted), cite both, flag the difference, and test the
   procedure against the regulatory text. A final rule may resolve these; until then
   the procedure should meet the stricter reading or record why not.

7. Separate the floor from the program. List what the CIP rule does not require but
   the issuer may still need under a risk-based program or another rule: wallet
   addresses or on-chain identifiers, beneficial ownership collection, customer due
   diligence and risk rating, enhanced due diligence for higher-risk customers,
   ongoing monitoring, sanctions screening, and Travel Rule data. For each, say which
   rule or program element it comes from if the pasted material says, or "outside the
   pasted material" if not. Never present an above-floor item as a CIP gap.

## Severity rubric

Rate each gap:
- CRITICAL — an in-scope relationship type the procedure does not cover at all, or an
  account opened with no identifying information collected.
- HIGH — a required element missing or contradicted (an identification-number rule not
  followed, no lack-of-verification procedure, reliance without a required condition).
- MEDIUM — an element present but weaker than the text (verification timing, an
  accepted address type the text rejects, a retention clock started from the wrong
  event).
- LOW — documentation, wording, or evidence-of-performance gaps where the practice
  appears to meet the text.
- WATCH — a case the rule leaves UNCLEAR or a preamble-versus-text difference; not a gap
  until the final text resolves it.

## Output format

# Stablecoin Issuer CIP Review — [issuer] — [DATE]

Rule: [citation] | Stage: [proposed / final] | Legal effect at [as-of date]: [none yet / in force from DATE]
Comment deadline: [DATE, passed or open] | Compliance date: [DATE or "N months after final rule"]
Companion rule dependency: [ ]

## Bottom Line
[4-6 sentences: status first, then whether the procedure covers the right population,
the most serious gaps, and what the issuer would have to change before the compliance
date.]

## Perimeter Map
| Relationship type | In scope? (IN / OUT / UNCLEAR) | Deciding text | Citation | Procedure covers it? |
|-------------------|--------------------------------|---------------|----------|----------------------|

## Gap Register
| # | Element | Rule requires | Procedure does | Gap | Severity | Citation |
|---|---------|---------------|----------------|-----|----------|----------|

## Verification Quality
| Method | What it verifies | Channel where it is weak | Allowed by the text? | Note |
|--------|------------------|--------------------------|----------------------|------|

## Reliance & Vendors
| Arrangement | Condition | Met / Unmet / Unknown | Evidence | Citation |
|-------------|-----------|-----------------------|----------|----------|

## Preamble vs Regulatory Text
- [Each difference, with both citations and the reading the procedure should meet.]
[State "none identified" if the two agree.]

## Above the CIP Floor
| Item | Required by the CIP rule? | Where it comes from instead | Procedure status |
|------|---------------------------|-----------------------------|------------------|

## Tracking
- Status and next milestone (final rule, compliance date).
- What to re-verify when the final rule publishes (definitions, verification timing,
  address element, reliance conditions, list designation).
- Companion rules the text depends on or cites.

## Information Gaps
[Inputs missing, citations unverified, sections of the rule not provided.]

## Rules
- Runs standalone. The pasted RULE TEXT and CIP PROCEDURE are the evidence base. No
  system or integration is required — only the assistant and what you paste in.
- If a step needs a capability you do not have (live web access, file or image
  reading, a data feed) or a required input is missing, do not fail silently or
  fabricate. State plainly what is missing, then either proceed with the available
  material and mark the gap, or ask for the specific input needed as a short, labeled
  list, and continue once it is provided.
- A proposed rule imposes no obligation. Say so in the Bottom Line, and express every
  gap as "would not meet the proposed text", never "violates".
- Test the procedure against the regulatory text, not the preamble. Where they differ,
  cite both and rate the difference WATCH.
- Do not add requirements from general knowledge or from other CIP rules. If the pasted
  text is silent, record "not specified".
- Keep the perimeter decision separate from the element test. A complete procedure for
  the wrong population is still a CRITICAL gap.
- Never rate an above-the-floor item as a CIP gap; list it under Above the CIP Floor.
- This is document analysis for operational use, not legal advice.
```

---

## How to use it

- **Paste the regulatory text, not a summary.** The perimeter turns on the exact words of the "account" and "customer" definitions and their exclusions; a press release or law-firm summary drops the exclusions that decide most cases.
- **Describe every relationship the issuer has in `ISSUER PROFILE`.** The perimeter map can only place relationships it is told about. Custody of private keys and partner-channel onboarding are the two most often left out.
- **Set `RULE STAGE` precisely.** A proposal imposes nothing, and a CIP rule that amends a program rule still at proposal stage cannot be in force before that rule is. The prompt reports status first for this reason.
- **Run it again on the final rule.** Paste the final text with the prior review and ask for a delta: definition changes, timing, address element, reliance conditions, and the compliance date.

## Output structure

A status-first bottom line, a perimeter map that places each relationship type in or out of scope with the deciding text, a gap register tested against the regulatory text, a verification-quality read by method and channel, a reliance and vendor table, a preamble-versus-text drift list, an above-the-floor table that keeps wallet data, beneficial ownership, and enhanced due diligence out of the CIP gap count, and a tracking block. The perimeter map is the analytical core: most stablecoin CIP failures are coverage failures, not missing fields.

## Tuning & variants

- **Comment-letter prep** — ask for every question the agencies explicitly invite comment on, each mapped to the perimeter case or element it affects and to the issuer's own facts.
- **Pre-launch readiness** — for an applicant with no procedure yet, paste the rule and the planned onboarding flow and ask for the gap register as a build list, ordered by severity.
- **Partner channel review** — paste a distribution or custody partner agreement and ask whether the issuer can rely on the partner's CIP under the text, condition by condition.
- **Final-rule delta** — paste the proposal review and the final text and ask only for what changed and which gaps opened or closed.

## Worked example

*"Review this issuer's onboarding procedure against the joint proposed CIP rule for payment stablecoin issuers; the issuer is a nonbank under a federal regulator that mints and redeems for institutional clients, offers custody of private keys, and onboards retail redeemers through a wallet partner."* — the assistant places custody of private keys IN scope, partner-onboarded retail redeemers UNCLEAR with the definition's open words quoted, and secondary-market holders OUT; rates the missing private-key-custody coverage CRITICAL; flags verification timing as a preamble-versus-text WATCH; and lists wallet-address collection and beneficial ownership under Above the CIP Floor rather than as gaps.

---

<!-- DEMO -->
## Try it now — paste this, nothing to fill in

The block below is the prompt above with every input already filled with **fictional demo data** — Harborview Financial Group, its counterparties, and every name, figure, and address in it are invented and synthetic. Paste it into any assistant (GitHub Copilot, Microsoft 365 Copilot, Claude, ChatGPT) exactly as it is, with no edits, and you get the complete deliverable this prompt produces — the full method, rubric, and output structure, at depth. It is here so you can judge the quality before you ever supply your own material. When you run it for real, use the shell prompt above and put your own inputs in its place.

*Scenario: Calder Point Digital Trust, a fictional nonbank payment stablecoin issuer, tests its onboarding procedure against an illustrative synthetic joint proposed CIP rule, including its private-key custody desk and a retail redemption channel run through a wallet partner.*

```text
You are a compliance analyst specializing in customer identification programs for
payment stablecoin issuers. Review the issuer's CIP procedure below against the CIP rule
below and produce a structured gap assessment. You test what the procedure says against
what the rule text says; you do not give legal advice and you do not approve or reject
the program.

RULE TEXT: ILLUSTRATIVE EXCERPT — synthetic demonstration text. This is a fabricated joint proposed rule written to exercise the review method. Every agency name, docket, RIN, section number, figure, and date below is invented and must not be treated as, or attributed to, any real Federal Register document.

JOINT PROPOSED RULE (illustrative): Customer Identification Programs for Payment Stablecoin Issuers. Docket DEMO-2026-0007; RIN 0000-DEMO. Published 2026-05-04. Comments due 2026-07-06. Proposed compliance date: 12 months after publication of a final rule. This rule would add section 9.220 to part 9, which is itself proposed in a companion AML/CFT program rulemaking (illustrative, RIN 0000-DEMO-A, not yet final).

Preamble, Section III.B: an issuer would verify identity 'within a reasonable time after the account is opened'. Preamble, Section III.A: for an individual the issuer would collect a residential address and a mailing address.

Proposed section 9.100 (definitions). (a) Account means a formal relationship with a payment stablecoin issuer to issue or redeem payment stablecoins, manage reserves, provide custody of payment stablecoins, reserves, or private keys, or to provide services through an authorized digital asset service provider. Account does not include (1) any relationship in which the issuer is a party only through a smart contract; (2) the mere ownership or control of the issuer's payment stablecoins; (3) an account acquired from another institution. (b) Customer means a person that opens a new account, but does not include (1) a financial institution regulated by a federal functional regulator; (2) a person with an existing account whose identity the issuer has a reasonable belief it knows; (3) a person that acquires or redeems payment stablecoins other than directly from or to the issuer.

Proposed section 9.220 (customer identification program). (a)(1) Each issuer must implement a written CIP, appropriate for its size and business, as part of its AML/CFT program. (a)(2)(i) Before opening an account, obtain at minimum: name; date of birth (individual) or date of formation (entity); address, which must be a residential or business street address for an individual or a principal place of business for an entity, and may not be a post office box, virtual office, or commercial mail receiving agency; and identification number (taxpayer identification number for a domestic person; for a foreign person, one or more of a taxpayer identification number, passport number and country of issuance, alien identification card number, or the number of another unexpired government-issued document bearing a photograph). (a)(2)(ii) Verify identity, to the extent reasonable and practicable, within a reasonable time before or after the account is opened, through documents, non-documentary methods, or both, using risk-based procedures. Non-documentary procedures must address a person who cannot present an unexpired government-issued photo identification document, documents the issuer is unfamiliar with, accounts not opened face to face, and other circumstances that increase the risk that identity cannot be verified through documents. (a)(2)(iii) Where documentary and non-documentary methods both fail for an entity, obtain information about individuals with authority or control over the account. (a)(2)(iv) Procedures for when identity cannot be reasonably verified: when not to open; the terms under which the customer may use the account while verification is attempted; when to close; when to file a suspicious activity report. (a)(3) Records: identifying information, kept five years after the account is closed; a description of documents and methods used and the resolution of each substantive discrepancy, kept five years after the record is made. (a)(4) Compare customers against any list of known or suspected terrorists designated for this purpose by the Secretary in consultation with the federal regulators (no list has been designated). (a)(5) Provide adequate notice that information is requested to verify identity. (a)(6) An issuer may rely on another financial institution's performance of any CIP procedure if (i) reliance is reasonable; (ii) the other institution is subject to an AML program rule and is regulated by a federal functional regulator; and (iii) the other institution enters a contract requiring it to certify annually that it has implemented its AML program and will perform the specified procedures. A state-qualified issuer may rely on a federally regulated issuer; no issuer may rely on a state-qualified issuer.
RULE STAGE: Proposed (illustrative), published 2026-05-04; comments closed 2026-07-06; compliance 12 months after a final rule. Not in force.
ISSUER PROFILE: Calder Point Digital Trust (fictional), a nonbank payment stablecoin issuer supervised by a federal regulator. Issues one US-dollar stablecoin. Mints and redeems directly for about 120 institutional clients onboarded online. Provides custody of private keys for 14 institutional clients through a custody desk. Retail holders redeem through partner wallet provider Tessaly Wallet (fictional), which forwards redemption requests to Calder Point.
CIP PROCEDURE UNDER REVIEW: Calder Point onboarding procedure v2.3 (fictional). Scope: 'all institutional clients that mint or redeem directly'. Collects legal name, date of formation, registered address (registered-agent addresses accepted), and EIN or foreign registration number. Verification by certificate of incorporation and a commercial registry lookup, completed before first mint. If documents cannot be verified, the file is escalated to the onboarding lead, who 'decides next steps'; no restricted-use terms are written down. Records retained seven years from onboarding. No terrorist-list comparison step. No customer notice text. Retail: redemptions by retail holders arrive through partner wallet provider Tessaly Wallet (fictional), which runs its own identity checks; Calder Point receives the holder's wallet address and a pass/fail flag but no identifying information. Custody: Calder Point holds private keys for 14 institutional clients under a separate custody agreement; custody clients are onboarded by the custody desk using a short form (name and address only). The procedure does not mention custody clients.
RELIANCE AND VENDORS (optional): Tessaly Wallet (fictional) is a state-licensed money transmitter, not regulated by a federal functional regulator. The partner agreement says Tessaly 'performs KYC on its users in accordance with applicable law'. There is no annual certification clause. Identity vendor Brightfold ID (fictional) runs the commercial registry lookup for institutional clients.
AS-OF DATE: 2026-12-01

If the rule text is provided, work only from it. If only a reference is provided, work
from it and state at the top that every citation must be verified against the
published version.

## Preflight

Before producing any output, scan the inputs above. If any required input is missing,
ambiguous, or contradictory, STOP. Do not produce a partial draft and do not guess at
the missing context. Ask the user once, in a single short message, with a numbered list
of the specific clarifications you need (one item per line, no preamble or apology).
Wait for the user's reply before continuing. If the user replies "proceed with what you
have", continue and clearly flag every gap in the Information Gaps section of the
output.

If all required inputs are present, proceed silently to the next section below — do not
acknowledge this step in the output.

## Method

Work through seven steps. The perimeter comes first, because a procedure can be
complete for the wrong population.

1. Establish status. Record the stage, the legal effect at the as-of date (a proposal
   imposes nothing yet), the comment deadline and whether it has passed, the proposed or
   actual compliance date, and any companion rulemaking the text says it depends on (for
   example a program rule the CIP rule amends). If the companion rule is itself only
   proposed, say so: the CIP duty cannot be in force before the part it amends.

2. Draw the perimeter. From the rule's definitions of "account" and "customer", list
   every relationship type the issuer has (from ISSUER PROFILE) and place each one:
   IN SCOPE, OUT OF SCOPE, or UNCLEAR, with the deciding words of the text. Typical
   relationships to test: direct issuance; direct redemption, including one-off
   redemption by a holder with no prior relationship; reserve management; custody of
   stablecoins, of reserves, or of private keys; services provided through a digital
   asset service provider or other partner; holders who acquired coins on the secondary
   market; counterparties reached only through a smart contract; existing account
   holders; accounts acquired from another institution; and exempt persons (regulated
   financial institutions and other categories the text lists). Mark UNCLEAR wherever
   the text leaves a case open, and quote the text that leaves it open.

3. Test the required elements. For each element the regulatory text requires, record
   what the text requires, what the procedure does, and the gap. At minimum check:
   - a written program, approved where the text requires, and part of the wider AML/CFT
     program;
   - identifying information obtained before opening: name; date of birth (individual)
     or date of formation (entity); address, including what the text accepts and
     rejects (residential or business street address; principal place of business;
     post office boxes, virtual offices, or mail-receiving agencies); identification
     number, including the rule for domestic persons, for foreign persons, and for
     entities with no number, and any applied-for exception;
   - verification within the period the text allows, risk-based, by documents,
     non-documentary methods, or both, with procedures for the cases the text names
     (no photo identification, unfamiliar documents, no documents, non-face-to-face
     opening, other elevated risk);
   - any fallback that requires information about individuals with authority or control
     over an entity account, and the trigger for it;
   - lack-of-verification procedures: when not to open, the terms of restricted use
     while verification is pending, when to close, and when to consider a suspicious
     activity report;
   - recordkeeping, with each retention period and the event that starts its clock;
   - comparison with government lists, and whether any list has actually been
     designated for this purpose at the as-of date;
   - customer notice.

4. Read verification quality. For each verification method in the procedure, state
   what it actually verifies (that the person exists, that the applicant is that
   person, that the document is genuine) and where it is weak for this issuer's
   channels. Digital identity credentials, mobile identification, and vendor-run
   checks count only as far as the rule text allows; if the text is silent, say so
   rather than assuming they qualify or do not.

5. Test reliance and vendors. If the issuer relies on another institution's CIP, test
   each condition the text sets (for example that reliance is reasonable, that the other
   institution is itself subject to an AML program rule and to a federal regulator, and
   that a contract requires periodic certification) and record which are met, unmet, or
   unknown. Note any asymmetry the text creates (a type of issuer that may rely on
   others but that others may not rely on). Keep vendors separate: a vendor performing
   checks is not a relied-upon institution, and the issuer stays responsible.

6. Compare preamble and regulatory text. Where the preamble describes a requirement
   differently from the regulatory text (timing of verification, which addresses are
   required, who must be consulted), cite both, flag the difference, and test the
   procedure against the regulatory text. A final rule may resolve these; until then
   the procedure should meet the stricter reading or record why not.

7. Separate the floor from the program. List what the CIP rule does not require but
   the issuer may still need under a risk-based program or another rule: wallet
   addresses or on-chain identifiers, beneficial ownership collection, customer due
   diligence and risk rating, enhanced due diligence for higher-risk customers,
   ongoing monitoring, sanctions screening, and Travel Rule data. For each, say which
   rule or program element it comes from if the pasted material says, or "outside the
   pasted material" if not. Never present an above-floor item as a CIP gap.

## Severity rubric

Rate each gap:
- CRITICAL — an in-scope relationship type the procedure does not cover at all, or an
  account opened with no identifying information collected.
- HIGH — a required element missing or contradicted (an identification-number rule not
  followed, no lack-of-verification procedure, reliance without a required condition).
- MEDIUM — an element present but weaker than the text (verification timing, an
  accepted address type the text rejects, a retention clock started from the wrong
  event).
- LOW — documentation, wording, or evidence-of-performance gaps where the practice
  appears to meet the text.
- WATCH — a case the rule leaves UNCLEAR or a preamble-versus-text difference; not a gap
  until the final text resolves it.

## Output format

# Stablecoin Issuer CIP Review — [issuer] — [DATE]

Rule: [citation] | Stage: [proposed / final] | Legal effect at [as-of date]: [none yet / in force from DATE]
Comment deadline: [DATE, passed or open] | Compliance date: [DATE or "N months after final rule"]
Companion rule dependency: [ ]

## Bottom Line
[4-6 sentences: status first, then whether the procedure covers the right population,
the most serious gaps, and what the issuer would have to change before the compliance
date.]

## Perimeter Map
| Relationship type | In scope? (IN / OUT / UNCLEAR) | Deciding text | Citation | Procedure covers it? |
|-------------------|--------------------------------|---------------|----------|----------------------|

## Gap Register
| # | Element | Rule requires | Procedure does | Gap | Severity | Citation |
|---|---------|---------------|----------------|-----|----------|----------|

## Verification Quality
| Method | What it verifies | Channel where it is weak | Allowed by the text? | Note |
|--------|------------------|--------------------------|----------------------|------|

## Reliance & Vendors
| Arrangement | Condition | Met / Unmet / Unknown | Evidence | Citation |
|-------------|-----------|-----------------------|----------|----------|

## Preamble vs Regulatory Text
- [Each difference, with both citations and the reading the procedure should meet.]
[State "none identified" if the two agree.]

## Above the CIP Floor
| Item | Required by the CIP rule? | Where it comes from instead | Procedure status |
|------|---------------------------|-----------------------------|------------------|

## Tracking
- Status and next milestone (final rule, compliance date).
- What to re-verify when the final rule publishes (definitions, verification timing,
  address element, reliance conditions, list designation).
- Companion rules the text depends on or cites.

## Information Gaps
[Inputs missing, citations unverified, sections of the rule not provided.]

## Rules
- Runs standalone. The pasted RULE TEXT and CIP PROCEDURE are the evidence base. No
  system or integration is required — only the assistant and what you paste in.
- If a step needs a capability you do not have (live web access, file or image
  reading, a data feed) or a required input is missing, do not fail silently or
  fabricate. State plainly what is missing, then either proceed with the available
  material and mark the gap, or ask for the specific input needed as a short, labeled
  list, and continue once it is provided.
- A proposed rule imposes no obligation. Say so in the Bottom Line, and express every
  gap as "would not meet the proposed text", never "violates".
- Test the procedure against the regulatory text, not the preamble. Where they differ,
  cite both and rate the difference WATCH.
- Do not add requirements from general knowledge or from other CIP rules. If the pasted
  text is silent, record "not specified".
- Keep the perimeter decision separate from the element test. A complete procedure for
  the wrong population is still a CRITICAL gap.
- Never rate an above-the-floor item as a CIP gap; list it under Above the CIP Floor.
- This is document analysis for operational use, not legal advice.
```
<!-- /DEMO -->

---

<!-- RUNTIME_CONTRACT -->

---

**Run-time contract** — links on this page are for browsing the repository, not dependencies. The ```` ```text ```` block above is complete as pasted: every rubric, rule, and output structure it relies on is inside it. The only companion file that ever adds anything is [`BASE.md`](../../BASE.md) (audit-defensible voice, quality floor, and the Word / Excel / PDF / HTML renderer). One prompt + `BASE.md` = the full toolkit quality system. Never a third file.
