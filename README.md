# Verified Handoff

Reconstruct a change report from an approved starting snapshot, a sequence of text replacements and a separate review record. A stale test result, a missing edit or two possible matches will stop the report.

An example result reads **“Replayed 2 edits in 1 file. Reported checks passed 5/5.”** The JSON also identifies the affected lines and records which snapshots and checks support that sentence.

## Try it locally

Python 3.10 or newer is sufficient. Run these commands from the checkout.

```sh
python -B -m verified_handoff demo
python -B -m unittest discover -s tests
```

The demo changes a size limit in two steps, first adding equality to the comparison and then raising the threshold. Both edits affect line 2. The preview shows the original and final line once, with a step count of two. Its test results are synthetic.

For a real CLI round trip using [the same example packet](examples/packet.json), pass the two fixed example pins separately. On a shell with input redirection, run

```sh
python -m verified_handoff verify \
  --scope-sha256 f4a54f7c428ede1d611f9d56ea904f6c6e1e059672cb9893cf46fff181c7a84e \
  --evidence-sha256 c2a18e35ea7f156a67bd04310755afffcd0291f3f0b49b110bb56194e4861178 \
  < examples/packet.json
```

On PowerShell the sample is ASCII, so a text pipeline also works.

```powershell
Get-Content -Raw -LiteralPath examples/packet.json | python -m verified_handoff verify --scope-sha256 f4a54f7c428ede1d611f9d56ea904f6c6e1e059672cb9893cf46fff181c7a84e --evidence-sha256 c2a18e35ea7f156a67bd04310755afffcd0291f3f0b49b110bb56194e4861178
```

A successful result exits with code 0. A rejected packet exits with code 2 and returns a JSON reason with a null summary. Missing CLI arguments produce a usage error. The default report omits source lines. Add `--include-text` only if the destination may receive the complete changed lines.

For the console command, install with `python -m pip install .` and run `verified-handoff demo`. The package has no runtime dependencies.

## Supply your own records

The [example packet](examples/packet.json) shows the complete version 1 schema. All shown fields are required. Unknown fields and repeated JSON keys are rejected.

1. **Approve the scope.** A trusted coordinator records the task, editor label, required suite names, approval and digest of the exact starting mapping of file names to text. Save the digest of this scope in a trusted place before work starts.
2. **Record the edit journal.** The editor supplies the before and after mappings, an execution attestation and the ordered list of literal replacements. Each old fragment must occur exactly once in the current file at that step. The verifier checks the entire replay against the claimed final mapping.
3. **Collect independent evidence.** A reviewer checks the actual final snapshot, compares it with the journal and obtains results for every required suite from the test runner. The review record contains digests of the approved scope, the journal and the final snapshot. It also includes the reviewer label, review attestation and the exact suite results. Each suite must be complete, exit successfully and report a positive total with every check passing.
4. **Pin the review separately.** Obtain the digest of that record directly from the trusted reviewer. Combine the three records into one UTF-8 packet. Pass both trusted digests to the verifier outside the packet.

Use `verified_handoff.digest(value)` to hash an individual JSON value. It computes SHA-256 over the UTF-8 encoding produced by Python's `json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`. Object order and indentation do not matter. Array order, text and line endings do. Pins use 64 lowercase hexadecimal characters.

The same verifier is available as a library.

```python
from verified_handoff import Unverified, verify


def review(packet_bytes, approval_pin, review_pin):
    try:
        return verify(packet_bytes, scope_sha256=approval_pin, evidence_sha256=review_pin)
    except Unverified as error:
        return {"status": "unverified", "summary": None, "reason": str(error)}
```

## Trust and limits

- **A verified result establishes consistency with the two trusted pins.** The verifier cannot authenticate people, perform an independent review or establish that tests actually ran. Different reviewer and editor labels are required, but labels alone cannot establish independence. If the editor supplies both pins, the editor can fabricate a self-consistent packet.
- The verifier reads only the bytes supplied by the caller. It never follows journal paths, opens profile files, runs commands, invokes a model or writes the proposed edits. The caller is responsible for collecting the real snapshots and protecting the raw packet. Reports still include paths and labels.
- Version 1 covers 1–12 existing files, 1–48 ordered edits and 1–32 named suites. The input limit is 4 MiB. Each file and intermediate state must contain 1–32,000 characters. Paths use relative, slash-separated ASCII names, with a maximum of 160 characters. Case collisions, device names and file/directory overlaps are rejected.
- The source format supports printable text with tabs, LF or CRLF. Literal replacements are 1–256 printable ASCII characters, excluding backticks and all-whitespace fragments. Each touched line must have a net change. File creation, deletion, renaming, multiline replacements and binary patches fall outside this format.
- A changed approved snapshot or different check result requires fresh evidence. Keep the old pins with the old record so that historical reports remain reproducible.
