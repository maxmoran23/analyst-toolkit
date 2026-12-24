# Model governance framing for the frameworks pillar

Every framework in this pillar is documented the way a model would be under the current
US interagency guidance on model risk management, whether or not an adopting
institution ends up classifying it as a model. This file defines that framing once;
each framework's `METHODOLOGY.md` carries a short section that instantiates it with
that framework's specifics. The framing cites only public guidance and contains no
institution-specific policy.

> **In plain terms:** The banking agencies describe what sound practice looks like for
> a model a bank relies on: build it for a stated purpose, test it, have someone
> objective challenge it, watch it over time, and be honest about what it cannot do.
> This page shows which of those practices each framework's files give evidence for,
> and which ones only the institution using it can supply.

## Public guidance referenced

| Document | Issuer and date | Status |
|---|---|---|
| **SR 26-2**, *Revised Guidance on Model Risk Management*, with its attachment *Supervisory Guidance on Model Risk Management* | Federal Reserve transmittal; attachment issued jointly by the Federal Reserve, the FDIC, and the OCC; April 17, 2026 | Current |
| **OCC Bulletin 2026-13**, *Model Risk Management: Revised Guidance* | OCC; April 17, 2026; carries the same attachment | Current |
| SR 11-7 / OCC Bulletin 2011-12 | Federal Reserve and OCC; April 2011 | Superseded by SR 26-2; rescinded by OCC Bulletin 2026-13 |
| SR 21-8 / OCC Bulletin 2021-19, the interagency statement on model risk management for BSA/AML systems | April 2021 | Superseded by SR 26-2; rescinded by OCC Bulletin 2026-13 |

Sources: [SR 26-2](https://www.federalreserve.gov/supervisionreg/srletters/SR2602.htm),
its [attachment](https://www.federalreserve.gov/supervisionreg/srletters/SR2602a1.pdf),
and [OCC Bulletin 2026-13](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html),
read on December 24, 2026. The Federal Reserve and OCC attachments carry the same
text. The attachment names the FDIC as a co-issuer; the FDIC's own transmittal was not
consulted for this page.

Also referenced by individual frameworks, and not re-checked for this revision:

- **FFIEC BSA/AML Examination Manual** — expectations for monitoring and screening
  systems, including that the logic be understood, documented, and tested.
- **FATF Recommendations 15 and 16** — for the blockchain/virtual-asset frameworks.
- **Wolfsberg Group** guidance on sanctions screening control effectiveness and on
  monitoring threshold tuning (above-the-line / below-the-line testing).

This is general domain reference, not legal advice. Confirm the current state of any
rule against the issuing body before relying on it.

## What the 2026 guidance changed

The 2026 column is taken from the text of SR 26-2, its attachment, and OCC Bulletin
2026-13. The 2011 column describes SR 11-7 as issued. The agencies no longer serve the
2011 letter at its original address, so that column was not re-read for this revision.

| Topic | SR 11-7 / OCC 2011-12 | SR 26-2 / OCC 2026-13 | Effect on this pillar |
|---|---|---|---|
| Status | In force from April 2011 | Supersedes SR 11-7 and SR 21-8. The OCC bulletin also rescinds Bulletins 2011-12, 2021-19, and 1997-24 and the *Model Risk Management* booklet of the Comptroller's Handbook | Pages cite SR 26-2 / OCC 2026-13. No page relied on the rescinded BSA/AML statement. |
| Supervisory weight | No comparable statement in the letter | Says it sets no "enforceable standards or prescriptive requirements" and that non-compliance will not draw supervisory criticism. Violations of law and unsafe or unsound practices remain actionable | This page describes sound practice and what the files evidence. It does not say "required" or "compliant". |
| Definition of a model | A quantitative method, system, or approach applying statistical, economic, financial, or mathematical theories, techniques, and assumptions to produce quantitative estimates | A "complex quantitative method, system, or approach" applying statistical, economic, or financial theories. Excludes simple arithmetic and "deterministic rule-based processes and software" with no such theory behind them | The largest change for this pillar. See the next section. |
| AI | Not addressed | Generative and agentic AI are outside the scope. Traditional statistical models and non-generative, non-agentic AI models are inside it | The engines contain no generative component. The prompt library in `prompts/` drives generative assistants and sits outside this guidance; an institution governs that use under its own risk-management practices. |
| Applicability | All supervised banking organizations, scaled to size and complexity | "Most relevant" to organizations with over $30 billion in total assets; may be relevant below that where exposure to model risk is significant | Nothing here depends on size. Stated so a smaller adopter does not over-read the mapping. |
| Risk-based tailoring | Rigor scaled to complexity and materiality | Assessing risk by materiality (exposure and purpose) is "an important consideration". A model the organization deems immaterial may need only identification and monitoring | Materiality and tier are the adopter's determination. The files supply the purpose and decision-role facts that determination needs. |
| Who validates | Emphasis on validation by staff independent of development and use, while noting that independence is not an end in itself | Quality of validation rests on "rigor and effectiveness of the review" rather than on organizational structure. Effective challenge still calls for expertise, enough independence to stay objective, and standing | The harness is developer testing that a reviewer can re-run. It is not presented as independent validation. |
| Frequency | Periodic review of each model at least annually | Timing, nature, and frequency vary with purpose, methodology, change, and data | Each `tuning.md` describes how to re-tune the engine for a real environment. How often is the adopter's to set. |
| Structure | Development, implementation, and use; validation with three core elements (conceptual soundness, ongoing monitoring, outcomes analysis), with vendor products covered inside it; governance, policies, and controls | Development and use; validation and monitoring with the same three components; governance and controls (roles, inventory, documentation); a separate section on vendor and other third-party products | The mapping table below follows the 2026 section order. |

OCC Bulletin 2026-13 also says the agencies plan a request for information covering
banks' use of AI, including generative and agentic AI. The AI row may change.

## Whether an engine is a "model" under the 2026 definition

The 2026 definition has two parts. A model is a complex quantitative method, and it
applies statistical, economic, or financial theory to turn input data into
quantitative estimates. A deterministic rule-based process with no such theory behind
its design or use is excluded.

Every engine in this pillar is deterministic: the same input always produces the same
output, and nothing is trained or fitted. That alone does not settle the question,
because the exclusion turns on whether statistical, economic, or financial theory
underpins the design or use. The engines differ on that point:

- Some rest on statistical method. `qa-sampling` derives sample sizes and upper
  deviation limits from the hypergeometric and binomial distributions. The
  name-matching engines weight tokens by how rare they are in the list (inverse
  document frequency).
- Others are named decision rules and expert-weighted composites, for example
  `customer-risk-rating` and `investigations-case-qa`.

This repository does not classify any engine. An institution's own model-definition
policy does that, engine by engine, and two institutions can reasonably reach
different answers. Either answer leaves the same files in use:

| The institution decides the engine is | What governs it | What the files provide |
|---|---|---|
| A model | Its model risk management practices, for which SR 26-2 describes sound practice | The evidence in the mapping table below |
| Not a model (a rule-based tool) | Its own risk management and governance practices, which the guidance says should guide controls for tools it does not cover | The same documentation and test evidence, used as tool documentation |

Where a framework page says "model", read it as "the engine, documented as a model
would be".

## How each engine's files map to SR 26-2

Every engine package has the same file set, so one table covers all of them. Three
statuses are used:

- **Mapped** — files in every package give direct evidence for the practice.
- **Partly mapped** — files evidence part of the practice; the cell says what is left
  to the adopter.
- **Not evidenced here** — an institutional practice that no repository file can
  evidence.

| SR 26-2 section | Practice the guidance describes | Evidence in each engine package | Status |
|---|---|---|---|
| III. Overview | Assess model risk from inherent risk, exposure, and purpose; set materiality | `README.md` states what the engine decides and what it never does. `METHODOLOGY.md` lists inputs, assumptions, and boundaries. These are the facts an assessment needs. No tier is assigned. | Partly mapped |
| III. Overview | Assess aggregate risk from shared assumptions, data, or methods | Engines import only the standard library and `frameworks/_lib/`, so the shared dependency is explicit and readable. No aggregate assessment is made. | Partly mapped |
| III. Overview | Effective challenge by objective experts with standing to effect change | Everything a challenger needs is published and re-runnable: `run_validation.py`, the seeded generator, and the negative controls where an engine has them. The challenge itself, and the challenger's independence and standing, are institutional. | Partly mapped |
| IV. Model development | Begin with a clear statement of purpose | `README.md`, the objective and intended-use text in `METHODOLOGY.md`, and the engine's brief in `REPRODUCE.json` | Mapped |
| IV. Model development | Test whether the model performs as intended, including alternative assumptions and data quality | `generate_synthetic_data.py` (seeded, labelled, with adversarial plants), `run_validation.py`, and `evidence/` (validation report, metrics, run manifest, and a threshold sweep where the engine has a threshold), plus multi-seed stability runs. All of it is on synthetic data: there is no out-of-time test and no test on production data. | Mapped |
| IV. Model use | Understand limitations; analyze any use beyond the intended purpose | The standing caveat in each `README.md`, the limits and boundaries stated in `METHODOLOGY.md`, the Limitations section of `evidence/VALIDATION-REPORT.md` where a pack has one, and the statement in `EVIDENCE.md` of what the evidence does not establish. Analysis of any new use is the adopter's. | Partly mapped |
| V. Validation and monitoring | Validation, generally before first use, by reviewers with the expertise to critique | None. No engine has been validated by an institution. The committed evidence is the developer's. | Not evidenced here |
| V. Conceptual soundness | Assess and document design, modeling choices, assumptions, data selection, and developmental testing | `METHODOLOGY.md` documents every input, weight, threshold, and rule with its rationale. The engine is readable standard-library Python and its dispositions carry named reasons. This is the material a validator assesses; the assessment is the validator's. | Partly mapped |
| V. Outcomes analysis | Compare model outputs with real-world outcomes against performance thresholds | `run_validation.py` and `evidence/` compare outputs with labels on a synthetic population, and `RIGOR-CONTRACT.md` makes the safety thresholds build gates. `tuning.md` describes re-tuning against the institution's own labelled data. No real-world outcome has been used. | Partly mapped |
| V. Ongoing monitoring | Check the model still performs as products, clients, data, and conditions change; respond to deterioration | `tuning.md` gives the re-tuning procedure, and several `METHODOLOGY.md` pages name the production metric to watch, such as override rate. The build gates and multi-seed runs guard against code regressions, which is change control and not monitoring. No production monitoring output exists. | Partly mapped |
| VI. Governance and controls | Policies, roles and responsibilities, and the role of internal audit | None. Each engine leaves the decision with a human by design, but ownership, approval, and audit are institutional. | Not evidenced here |
| VI. Model inventory | Hold enough information on each model to understand its risk | `REPRODUCE.json` and `EVIDENCE.md` record, per engine, the audience, the question answered, the positive class where one applies, the reproduction command, and a results digest. That is the content of an inventory entry. The inventory is the institution's record. | Partly mapped |
| VI. Documentation | Documentation that supports continuity and the tracking of recommendations and exceptions | The fixed package standard in [`README.md`](README.md), a run manifest in every evidence pack, and CI that re-derives the evidence so it cannot drift from the code. Tracking validation recommendations and exceptions is institutional. | Partly mapped |
| VII. Vendor and other third-party products | Understand a third-party product's design, data, and performance; validate it; monitor it; document customization | To an adopter, an engine taken from this repository is a third-party product. Source, generator, methodology, and evidence are all published, so the proprietary-opacity problem the guidance describes does not arise. Engines that consume upstream vendor data name that dependency in `METHODOLOGY.md` as something to validate. The adopter's own validation, monitoring, and record of any customization remain to be done. | Partly mapped |

Two practices are mapped, ten are partly mapped, and two are not evidenced here.
The repository's contribution is concentrated in development, documentation, and
reproducible testing. Validation, monitoring in production, and governance belong to
the institution that puts an engine to use.

## Reading the per-engine governance sections

Most `METHODOLOGY.md` pages close with a governance section under four headings. The
first three are the validation components named in Section V of the guidance. The
fourth restates the limitations that Sections IV and V ask users to understand. Read
each heading with the status above in mind:

| Heading in `METHODOLOGY.md` | SR 26-2 location | What it evidences |
|---|---|---|
| Conceptual soundness | V, Components of Model Validation | The documentation and readable code a validator would assess |
| Outcomes analysis | V, Components of Model Validation | Developer testing against synthetic labels. Analysis against real outcomes is the adopter's |
| Ongoing monitoring | V, Components of Model Validation | Change-control gates and a re-tuning procedure. Monitoring in production is the adopter's |
| Limitations and assumptions | IV, Model Use; V | The stated boundaries of the engine and of its evidence |

## The asymmetric-error posture (common to all frameworks)

These are compliance tools, where the two error types are not equal in cost:

- A **false negative** (clearing a real hit) is a regulatory and legal failure;
  its tolerated rate is zero.
- A **false positive** (keeping a non-hit) is operational cost; reducing it is the
  value, but never at the expense of the line above.

Accordingly, every framework's auto-clear path is gated on a **named, provable
cause** — never a bare score — and false-negative safety is enforced as a build
gate (a validation run fails if the engine ever auto-clears a labelled true
positive). This gives a challenger something concrete to attack: the safety property
is a test the code must pass, not a claim in a document.

## Work boundary

Everything in this pillar is generic and synthetic. Worked examples use fictional
entities (the recurring institution is **Harborview Financial Group**, the recurring
counterparty **Meridian Digital Exchange**). No employer-specific data, no client
names, no non-public information appears anywhere.
