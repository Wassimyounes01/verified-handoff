# Verified Handoff

**Check a change report against the edits and the test results behind it.** Verified Handoff replays ordered text replacements against an approved snapshot. A missing edit, ambiguous match or stale review stops the report.

[Quick start](#quick-start) · [Verify a packet](#verify-a-packet) · [Prepare records](#prepare-your-records) · [Python](#python-example) · [Limits](#trust-and-limits)

## Does the approval cover this exact version?

An editor increases a limit from 4 to 8. A reviewer checks the version with 8. Someone then sends a version with 12 and the earlier review attached. When the file and the recorded edits disagree, the handoff fails instead of inheriting the earlier approval.

- **Review AI edits** — Replay each proposed replacement against the starting text. Find edits that were left out of a polished summary.
- **Hand work to another shift** — Send the approved scope and independent review records with the change packet. A teammate can check the final text without reconstructing the entire conversation.

> [!TIP]
> Run `python -B -m verified_handoff demo`. Follow the two edits in [the example packet](examples/packet.json) and compare them with the single final change.

The tool checks records you supply. It cannot prove that a reviewer ran the tests or that their identity is genuine.

## Find a missing accessibility check in a release handoff

A chat summary says “all tests passed.” The author may mean that all tests they ran passed, even if the release brief required an additional check.

**Worked example** — Require both `layout` and `keyboard` checks for a navigation edit. Prepare a test packet in which the reviewer reports four passing layout tests and omits keyboard results. Even with matching edits and trusted record fingerprints, verification should stop. Run the missing checks, obtain fresh review evidence and verify the complete packet again.

**What you gain** — The recipient can compare the required check names and totals without rereading the conversation. A missing suite has a clear owner and next step.

**When to keep it simple** — For a small personal edit, use your test runner directly. This check relies on trustworthy supplied evidence.

[Compare related tools](../../../genesis-suite/blob/codex/initial-release/TOOLS.md) · [Test against your current workflow](../../../genesis-suite/blob/codex/initial-release/WORKFLOWS.md)

## Quick start

Run this offline demo from the checkout with **Python 3.10+**. No runtime dependencies are required.

```sh
python -B -m verified_handoff demo
```

> **Replayed 2 edits in 1 file. Reported checks passed 5/5.**

The [sample packet](examples/packet.json) changes a size limit twice on line 2 of `limits.py`. The demo shows one net change and records both steps.

| Original | First edit | Final |
| --- | --- | --- |
| `size < 4` | `size <= 4` | `size <= 8` |

The five reported checks are synthetic. **Verification checks that the records agree.** The verifier cannot establish whether someone actually ran the tests.

Install the console command with `python -m pip install .` and run `verified-handoff demo`. Run the offline test suite with `python -B -m unittest discover -s tests`.

## Verify a packet

A **pin** is the SHA-256 digest of a trusted record. Supply the scope pin from the approver and the evidence pin from an independent reviewer. The example below uses two fixed pins for [the sample packet](examples/packet.json).

### Shell

```sh
python -m verified_handoff verify \
  --scope-sha256 f4a54f7c428ede1d611f9d56ea904f6c6e1e059672cb9893cf46fff181c7a84e \
  --evidence-sha256 c2a18e35ea7f156a67bd04310755afffcd0291f3f0b49b110bb56194e4861178 \
  < examples/packet.json
```

### PowerShell

The supplied example is ASCII, so a text pipeline also works.

```powershell
Get-Content -Raw -LiteralPath examples/packet.json | python -m verified_handoff verify `
  --scope-sha256 f4a54f7c428ede1d611f9d56ea904f6c6e1e059672cb9893cf46fff181c7a84e `
  --evidence-sha256 c2a18e35ea7f156a67bd04310755afffcd0291f3f0b49b110bb56194e4861178
```

| Exit code | Result |
| --- | --- |
| `0` | A verified JSON report with the change summary and the reported checks. |
| `2` | A rejected packet returns a JSON reason and a null summary. Missing arguments produce a usage error. |

**Source lines are omitted by default** when using `verify`. Add `--include-text` only if the destination may receive the entire changed lines. Reports still include file paths and labels.

## Prepare your records

The [version 1 schema](examples/packet.json) requires every field shown. The verifier rejects unknown fields and repeated JSON keys.

1. **Approve the scope.** A trusted coordinator records the task, editor label, required suite names, approval and digest of the exact initial mapping of filenames to text. Save the scope pin before work begins.
2. **Record the journal.** The editor supplies before and after mappings, an execution attestation and the ordered replacements. Each old fragment must occur exactly once in the current file at that step. The complete replay must match the final mapping.
3. **Collect independent evidence.** A reviewer checks the actual final snapshot against the journal and obtains results from the test runner. Record the reviewer label, review attestation, suite results and digests of the approved scope, journal and final snapshot. Each required suite must be complete, exit successfully and report a positive total with every check passing.
4. **Pin the review.** Obtain the evidence pin directly from the reviewer. Combine the three records into one UTF-8 packet. Pass the two trusted pins separately to the verifier.

Use `verified_handoff.digest(value)` to hash an individual JSON value. It computes SHA-256 over the UTF-8 encoding produced by Python’s `json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`. Object order and indentation do not matter. Array order, text and line endings do. Each pin is 64 lowercase hexadecimal characters.

## Python example

```python
from verified_handoff import Unverified, verify


def review(packet_bytes, approval_pin, review_pin):
    try:
        return verify(packet_bytes, scope_sha256=approval_pin, evidence_sha256=review_pin)
    except Unverified as error:
        return {"status": "unverified", "summary": None, "reason": str(error)}
```

## Trust and limits

**Keep approval and review independent.** Different editor and reviewer labels are required, but labels cannot authenticate people or prove independence. An editor who supplies both pins can fabricate a consistent packet. Refresh evidence after a changed approval or test result. Keep old pins with their original records.

**Protect the raw packet.** The verifier reads only the bytes supplied by the caller. It never follows journal paths, opens profile files, runs commands, invokes a model or writes proposed edits. Collecting real snapshots and protecting their contents remain the caller’s responsibility.

| Version 1 constraint | Accepted input |
| --- | --- |
| Packet | Up to **4 MiB**, covering 1–12 existing files, 1–48 edits and 1–32 named suites |
| Files | 1–32,000 characters per file at every step. Printable text, tabs, LF and CRLF are supported. |
| Paths | Relative, slash-separated ASCII names up to 160 characters. Case collisions, device names and file/directory overlaps are rejected. |
| Replacements | 1–256 printable ASCII characters per fragment, excluding backticks and all-whitespace fragments. Each touched line needs a net change. |

File creation, deletion, renaming, multiline replacements and binary patches fall outside this format.
