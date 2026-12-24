# Deployment — putting the engine behind an extraction workflow

Follows the shared pattern in [`../DEPLOYMENT-PATTERN.md`](../DEPLOYMENT-PATTERN.md). No
integration is claimed to be built. This page maps the package's parts to the surfaces
they would occupy.

> **In plain terms:** Today the engine runs from the command line on any machine with
> Python. In a bank's Microsoft environment the same code would sit behind a small web
> function. A model or an analyst extracts candidate red flags from a new publication,
> the function checks and reconciles them, a reviewer approves in a work queue, and only
> then does the inventory table change.

## Today: command line

```bash
python3 engine.py reconcile --inventory inventory.json --candidates intake.json \
    --log run-log.jsonl --out proposals.json
python3 engine.py apply --inventory inventory.json --proposals proposals.json \
    --approval approval.json --log run-log.jsonl
python3 engine.py horizon --log horizon-log.json --items scan.json \
    --scan-date 2026-04-09 --out horizon-report.json
python3 engine.py verify-log --log run-log.jsonl
```

Standard library only, no network access, no model call. The same inputs give the same
proposals and the same identifiers.

## Copilot Studio / Power Platform mapping

| This package | Target | Becomes |
|---|---|---|
| `engine.reconcile` | An **Azure Function** exposed through a **Power Platform custom connector**, called as a **Copilot Studio** action | The tool an extraction agent must call with each candidate's quote and source text. The agent receives proposals; it has no path to the inventory. |
| `engine.apply_approval` | A second Azure Function, callable only from the approval flow | The single writer to the inventory. It takes an approval record created by a person in the flow, never one composed by the agent. |
| The inventory | A **Dataverse** table (entries) with a child table (sources) | The controlled inventory. Write access is limited to the apply function's identity. |
| Proposals | A Dataverse table surfaced in a **Power Automate** approval | The reviewer's queue: quote, closest entry, differing terms, reason codes. `REVIEW` items require an explicit choice. |
| The run log | An append-only store with retention and write protection outside the function's control | The reconstruction record. `verify-log` runs on a schedule and on demand. |
| `engine.horizon_scan` | A scheduled Power Automate flow calling an Azure Function | The daily or weekly scan that posts only `NEW`, `UPDATED` and `REVIEW` matters and carries the rest forward. |
| [`METHODOLOGY.md`](METHODOLOGY.md) | Agent instructions and the model-governance record | What the extraction agent is told about quoting verbatim, and what a validator reads. |
| The generator and [`evidence/`](evidence/) | Test cases and the validation pack | The pre-deployment test set, to be supplemented with labelled pairs from the institution's own material. |

## Properties that make this clean

- **The agent cannot write.** Extraction and reconciliation are separated from the one
  function that changes the inventory, and that function accepts only an approval bound
  to a specific run and inventory hash.
- **A fabricated quote stops at the first step.** The agent must supply the source text
  with the quote. A quote that is not in it is rejected and logged.
- **Idempotent by construction.** A retried or repeated call produces no second
  proposal, so a flow can retry safely.
- **Stale approvals fail closed.** If the inventory changed after the proposals were
  made, the approval is refused and the proposals are evaluated again.

## What the deployment must add

The engine records a reviewer's name. The platform must supply the identity behind it,
the entitlement to approve, segregation between the person who extracts and the person
who approves, and a log store the function cannot rewrite. Source texts are hashed, not
stored: retain the publications themselves under the institution's records policy so a
quote can be re-verified later.

Real Microsoft surfaces only: Copilot Studio actions, Power Platform custom connectors,
Power Automate, Azure Functions and Dataverse. Current surface names and licensing
should be confirmed before implementation.
