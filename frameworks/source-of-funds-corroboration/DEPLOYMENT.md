# Deployment — mapping to Microsoft Copilot Studio / Power Platform

Follows the shared pattern in [`../DEPLOYMENT-PATTERN.md`](../DEPLOYMENT-PATTERN.md).
Nothing here assumes any particular tenant or licence; it describes one possible
target architecture.

> **In plain terms:** When an institution deploys this on Copilot Studio or Power Platform, the
> corroboration engine becomes a tool an agent calls on each source-of-funds
> declaration; the methodology becomes the agent's instructions and its explanation
> of *why* a claim was or was not supported; and the synthetic customers become the
> test pack that proves it behaves before go-live.

## The three-asset mapping

| This framework | Copilot Studio / Power Platform target | Becomes |
|---|---|---|
| `score_declaration` — deterministic, declaration and wallet evidence in → tiers, overlay and route out | A **Power Platform custom connector** or **Azure Function**, called as a **Copilot Studio action/tool** | The corroboration logic, run server-side; the agent receives the route, the per-claim tiers and the reason codes, and never re-implements a rule. |
| `METHODOLOGY.md` — contract, rules, and what the engine cannot detect | The **agent instructions** + grounding | The agent's contract (explain from reason codes only; never describe `STANDARD_REVIEW` as verification; never accept or refuse a customer) and its explainability script. |
| `generate_synthetic_data.py` + `evidence/` + `reference-data/` | **Test cases** + pre-deployment validation pack | The synthetic declarations become the regression set; the validation report is a candidate input to an institution's own model validation. |

## The connector schema

The input and output contracts in section 2 of [`METHODOLOGY.md`](METHODOLOGY.md)
are the connector schema. Three properties matter at the boundary:

- **Absent is not zero.** An unscreened wallet sends no exposure figures, and a
  wallet without an export sends `evidence_available = false` and no facts. A
  connector that fills gaps with `0` turns unknown into clean and defeats the route
  logic. Map missing values to absent.
- **Unregistered values are rejected.** A counterparty label, source category or
  proof type outside the registered sets raises an error. Map the provider's label
  taxonomy explicitly, and send what cannot be placed as `unattributed`.
- **The reason codes are the explanation.** `scorer.REASONS` is the complete
  vocabulary. The agent narrates from the codes returned and adds nothing.

## The attribution dependency

This engine sits *downstream* of a chain-analytics layer that supplies inflow by
counterparty category and hard-risk exposure shares per wallet. In a Copilot Studio
deployment that provider is a separate connector the agent calls first, and its
output is passed to this engine. The provider's attribution is validated in its own
right; this engine's evidence shows what assumed attribution error costs and does
not vouch for any provider.

## Controls that stay outside the tool

The engine cannot detect a fabricated declaration that matches the wallets (section
4 of the methodology). A deployment therefore keeps, as separate steps a person
owns: review of supporting documents, confirmation of an exchange statement with the
exchange that issued it, beneficial-ownership enquiry, and the decision itself. The
agent's instructions should state that a `STANDARD_REVIEW` result removes none of
them.

## Properties that make this clean

- **Determinism is the integration contract** — the same declaration and evidence in,
  the same tiers, overlay and route out.
- **The human boundary survives deployment** — the tool sorts and writes the basis;
  acceptance, refusal, exit and any report stay with a person.
- **Unknown routes to a person by construction** — the lowest-scrutiny route is a
  conjunction that missing evidence cannot satisfy, in the tool as in the code.
- **Reuse travels** — the `_lib` validation and attestation primitives are shared
  across the pillar.

Real Microsoft surfaces only — Copilot Studio actions/tools, Power Platform custom
connectors, Power Automate, Azure Functions. No integration is claimed built; confirm
current terminology against Microsoft Learn before implementation.
