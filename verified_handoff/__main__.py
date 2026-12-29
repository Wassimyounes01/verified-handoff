"""Command-line interface. Journal paths are always inert text."""
import argparse
import json
import sys

from .core import MAX_BYTES, Unverified, digest, verify
from .example import sample, sample_bytes


def main(argv=None):
    parser = argparse.ArgumentParser(prog="verified-handoff", allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("demo", help="show a checked synthetic handoff")
    check = actions.add_parser("verify", help="read one UTF-8 JSON packet from stdin",
                               allow_abbrev=False)
    check.add_argument("--scope-sha256", required=True)
    check.add_argument("--evidence-sha256", required=True)
    check.add_argument("--include-text", action="store_true",
                       help="include full changed lines in the JSON result")
    args = parser.parse_args(argv)
    try:
        if args.action == "demo":
            example = sample()
            result = verify(sample_bytes(), scope_sha256=digest(example["scope"]),
                            evidence_sha256=digest(example["evidence"]), include_text=True)
            result["synthetic"] = True
        else:
            result = verify(sys.stdin.buffer.read(MAX_BYTES + 1),
                            scope_sha256=args.scope_sha256,
                            evidence_sha256=args.evidence_sha256,
                            include_text=args.include_text)
    except (OSError, Unverified) as exc:
        reason = str(exc) if isinstance(exc, Unverified) else "input failed"
        print(json.dumps({"status": "unverified", "summary": None, "reason": reason}))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
