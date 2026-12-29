"""Include malformed records whose digests have been recomputed to isolate checks."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from verified_handoff import MAX_BYTES, Unverified, digest, verify
from verified_handoff.example import sample, sample_bytes

BASE = Path(__file__).resolve().parents[1]
SCOPE = "f4a54f7c428ede1d611f9d56ea904f6c6e1e059672cb9893cf46fff181c7a84e"
EVIDENCE = "c2a18e35ea7f156a67bd04310755afffcd0291f3f0b49b110bb56194e4861178"


def checked(data, **kwargs):
    return verify(data, scope_sha256=SCOPE, evidence_sha256=EVIDENCE, **kwargs)


def encode(packet):
    return json.dumps(packet).encode()


def repin(packet):
    scope, journal, evidence = packet["scope"], packet["journal"], packet["evidence"]
    scope["before_sha256"] = digest(journal["before"])
    evidence.update(scope_sha256=digest(scope), journal_sha256=digest(journal),
                    after_sha256=digest(journal["after"]))
    return packet


def validate(packet, *, update=True):
    if update:
        repin(packet)
    return verify(encode(packet), scope_sha256=digest(packet["scope"]),
                  evidence_sha256=digest(packet["evidence"]))


class OrderedEdits(unittest.TestCase):
    def test_preview_is_opt_in_and_has_no_intermediate_line(self):
        raw = (BASE / "examples/packet.json").read_bytes()
        self.assertEqual(json.loads(raw), sample())
        result = checked(raw)
        self.assertEqual(result["changes"], [{"path": "limits.py", "line": 2, "steps": 2}])
        self.assertNotIn("return size", json.dumps(result))
        preview = checked(raw, include_text=True)["changes"][0]
        self.assertEqual(preview["before"], "    return size < 4")
        self.assertEqual(preview["after"], "    return size <= 8")
        with self.assertRaises(Unverified):
            checked(raw, include_text=1)

    def test_reordered_json_and_bom(self):
        reordered = json.dumps(sample(), sort_keys=True, separators=(",", ":"))
        self.assertEqual(checked(reordered.encode("utf-8-sig")), checked(sample_bytes()))

    def test_multiple_files_and_lines(self):
        data = sample()
        journal = data["journal"]
        journal["before"]["lib/a.txt"] = "lower\nupper\n"
        journal["after"]["lib/a.txt"] = "low\nhigh\n"
        journal["edits"].insert(1, {"path": "lib/a.txt", "old": "lower", "new": "low"})
        journal["edits"].append({"path": "lib/a.txt", "old": "upper", "new": "high"})
        report = validate(data)
        self.assertEqual([x["steps"] for x in report["changes"]], [2, 1, 1])
        self.assertEqual(report["summary"], "Replayed 4 edits in 2 files. Reported checks passed 5/5.")

    def test_reordered_replacements(self):
        data = sample()
        data["journal"]["edits"].reverse()
        with self.assertRaisesRegex(Unverified, "missing"):
            validate(data)

    def test_ambiguous_after_intermediate_edit(self):
        data = sample()
        journal = data["journal"]
        journal["edits"][0]["new"] = "aa" + "a"
        journal["edits"][1].update(old="aa", new="z")
        journal["after"]["limits.py"] = "def fits(size):\r\n    return za\r\n"
        with self.assertRaisesRegex(Unverified, "ambiguous"):
            validate(data)

    def test_net_undo(self):
        data = sample()
        journal = data["journal"]
        journal["edits"][1]["new"] = journal["edits"][0]["old"]
        journal["after"] = journal["before"].copy()
        with self.assertRaisesRegex(Unverified, "cancelled"):
            validate(data)

    def test_unrecorded_change_and_line_endings(self):
        for extra in ("\n", " ", "\r\n"):
            data = sample()
            data["journal"]["after"]["limits.py"] += extra
            with self.assertRaisesRegex(Unverified, "differs"):
                validate(data)

    def test_unlisted_file(self):
        data = sample()
        data["journal"]["edits"][0]["path"] = "other.py"
        with self.assertRaisesRegex(Unverified, "unapproved"):
            validate(data)

    def test_mismatched_tree(self):
        data = sample()
        data["journal"]["after"]["new.py"] = "extra"
        with self.assertRaisesRegex(Unverified, "scope"):
            validate(data)

    def test_empty_and_oversize_journal(self):
        for n in [0, 25]:
            data = sample()
            data["journal"]["edits"] *= n
            with self.assertRaisesRegex(Unverified, "invalid edits"):
                validate(data)

    def test_bad_literal(self):
        for value in [None, False, 2, [], "", "\t", " ", "a\nb", "x" * 257, chr(96)]:
            data = sample()
            data["journal"]["edits"][0]["new"] = value
            with self.assertRaisesRegex(Unverified, "literal"):
                validate(data)


class ScopeAndEvidence(unittest.TestCase):
    def test_changed_pins(self):
        for key, value in [("scope", "task"), ("evidence", "reviewer")]:
            data = sample()
            data[key][value] = "renamed"
            with self.assertRaisesRegex(Unverified, key + " drift"):
                checked(encode(data))

    def test_stale_links(self):
        for key, field in [("scope", "before_sha256"), ("evidence", "after_sha256"),
                           ("evidence", "journal_sha256"), ("evidence", "scope_sha256")]:
            data = sample()
            data[key][field] = "a" * 64
            if key == "scope":
                data["evidence"]["scope_sha256"] = digest(data["scope"])
            with self.assertRaises(Unverified):
                validate(data, update=False)

    def test_equivalent_final_state_different_edit_journal(self):
        data = sample()
        data["journal"]["edits"][0]["new"] = "size < 8"
        data["journal"]["edits"][1]["old"] = "size < 8"
        with self.assertRaisesRegex(Unverified, "unmatched review"):
            checked(encode(data))

    def test_independent_reviewer_label(self):
        data = sample()
        data["evidence"]["reviewer"] = "BUILDER"
        with self.assertRaisesRegex(Unverified, "labels match"):
            validate(data)

    def test_missing_or_non_boolean_attestations(self):
        for key, field in [("scope", "approved"), ("journal", "executed"), ("evidence", "reviewed")]:
            for bad in (0, 1, None, "yes", False):
                data = sample()
                data[key][field] = bad
                with self.assertRaisesRegex(Unverified, "attestation"):
                    validate(data)

    def test_incomplete_or_false_checks(self):
        for key, value in [("exit", False), ("exit", 1), ("complete", 1), ("complete", False),
                           ("passed", 1), ("passed", True), ("total", 0), ("total", 1_000_001)]:
            data = sample()
            data["evidence"]["checks"]["boundary"][key] = value
            with self.assertRaises(Unverified):
                validate(data)

    def test_required_names_must_match(self):
        for names in [[], ["boundary"], ["regression", "other"], ["boundary", "Boundary"]]:
            data = sample()
            data["scope"]["required_checks"] = names
            with self.assertRaises(Unverified):
                validate(data)

    def test_path_aliases(self):
        for path in ["../a", "CON", "nul.txt", ".env", "a/./b", "a/COM1.txt", "aux",
                     "a/..", "/tmp", "d:/x", "x\\y", "limits.py/a", "LIMITS.py", "a//b", "a."]:
            data = sample()
            for tree in ("before", "after"):
                data["journal"][tree][path] = "x"
            with self.assertRaisesRegex(Unverified, "path"):
                validate(data)

    def test_source_text_boundaries(self):
        for value in ["", "\x00", "\u202e", "\u200d", "\ufeff", "\n\r", "x" * 32001]:
            data = sample()
            data["journal"]["before"]["limits.py"] = value
            with self.assertRaises(Unverified):
                validate(data)

    def test_unknown_field(self):
        data = sample()
        data["evidence"]["checks"]["boundary"]["command"] = "ignored"
        with self.assertRaisesRegex(Unverified, "invalid fields"):
            validate(data)

    def test_duplicate_json_keys_even_in_nested_objects(self):
        raw = sample_bytes().replace(b'"exit": 0', b'"exit": 1, "exit": 0')
        with self.assertRaisesRegex(Unverified, "duplicate"):
            checked(raw)

    def test_input_boundary(self):
        for raw in [b"", b"\xff", b"{}", b"[" * 4000, b"NaN", b"0.5", b"3" * 1000,
                    b" " * (MAX_BYTES + 1), sample_bytes().replace(b'"builder"', b'"\\ud800"')]:
            with self.assertRaises(Unverified):
                checked(raw)


class Command(unittest.TestCase):
    def invoke(self, *args, data=b""):
        return subprocess.run([sys.executable, "-B", "-m", "verified_handoff", *args],
                              input=data, capture_output=True, cwd=BASE, timeout=15)

    def test_demo(self):
        result = self.invoke("demo")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(json.loads(result.stdout)["synthetic"])

    def test_verify_and_reject(self):
        args = ("verify", "--scope-sha256", SCOPE, "--evidence-sha256", EVIDENCE)
        result = self.invoke(*args, data=sample_bytes())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), checked(sample_bytes()))
        invalid = self.invoke(*args, data=sample_bytes().replace(b"size <=", b"UNTRUSTED"))
        self.assertEqual(invalid.returncode, 2)
        self.assertNotIn(b"UNTRUSTED", invalid.stderr + invalid.stdout)
        self.assertIsNone(json.loads(invalid.stdout)["summary"])

    def test_no_implicit_pins(self):
        result = self.invoke("verify", data=sample_bytes())
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
