#!/usr/bin/env python3
"""Assemble and verify a package from a closed JSON spec."""

import argparse
import ctypes
from dataclasses import dataclass
import errno
from fnmatch import fnmatchcase
from functools import cached_property
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


EXCLUDED = {"build-brief.md", "grade-brief.md", "package.json"}
BASELINE = "BASELINE.sha256"
GRADE = "GRADE-INPUTS.sha256"
TREE = "TREE-MANIFEST.sha256"
PINS = "dryrun-pins.sha256"
RECEIPT = "STAGING-PASS.json"
MANIFESTS = {BASELINE, GRADE, TREE, PINS}
GENERATED = {"status.txt", "follow-on.json"}
BRIEF_NAMES = {
    "relay": {"brief.md"},
    "seat-build": {"brief.md", "build-brief.md"},
    "seat-grade": {"grade-brief.md"},
}
FIXTURES = {
    "bf5-relay": ("relay", "df601c42e8d2bfdc50d436373b0600afcaf252b43d71255dc360bf176be439d3"),
    "bf6-seat": ("seat-build", "e6c2378907708d630bdbc02df32c75e3f4afb74eb7b8dcd1d1609df17c681154"),
}


class Refusal(Exception):
    def __init__(self, reason, detail):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


@dataclass(frozen=True)
class File:
    data: bytes
    executable: bool = False

    @cached_property
    def sha256(self):
        return hashlib.sha256(self.data).hexdigest()


def fields(value, names):
    if not isinstance(value, dict) or set(value) != set(names.split()):
        raise Refusal("SPEC_FIELDS", f"expected object with keys {names}")


def string(value, label):
    if not isinstance(value, str) or not value or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value):
        raise Refusal("SPEC_VALUE", f"{label} must be a nonempty, single-line string")
    return value


def pattern(value, regex, label):
    if not re.fullmatch(regex, string(value, label)):
        raise Refusal("SPEC_VALUE", f"invalid {label}")
    return value


def relative(value, *, root=False):
    if value == "" and root:
        return value
    value = string(value, "relative path")
    if "\\" in value or any(p in {"", ".", ".."} or p.lower() == ".git" for p in value.split("/")):
        raise Refusal("SPEC_PATH", f"noncanonical relative path {value!r}")
    return value


def launch_part(name):
    return name.startswith(".codex-rc-")


def has_launch_part(path):
    return any(launch_part(part) for part in PurePosixPath(path).parts)


def read_json(data):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise Refusal("SPEC_FIELDS", f"duplicate JSON key {key!r}")
            value[key] = item
        return value

    def invalid_constant(_):
        raise Refusal("SPEC_VALUE", "nonfinite JSON constant")

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant)


def validate_pin(pin):
    pattern(pin, r"[a-f0-9]{64}", "SHA-256")


def validate_commit(commit):
    pattern(commit, r"[a-f0-9]{7,64}", "Git commit")


def paths(value):
    if not isinstance(value, list):
        raise Refusal("SPEC_VALUE", "manifest order and direct pins must be arrays")
    for path in value:
        relative(path)
    return value


def load_spec(spec_path):
    spec = read_json(spec_path.read_bytes())
    fields(spec, "version shape package fixture brief brief_path inputs inventory follow_on manifest_order relay")
    if type(spec["version"]) is not int or spec["version"] != 1:
        raise Refusal("SPEC_VALUE", "expected schema version 1")
    shape = string(spec["shape"], "shape")
    if shape not in BRIEF_NAMES:
        raise Refusal("SPEC_VALUE", "unknown package shape")
    pattern(spec["package"], r"[a-z0-9]+(?:-[a-z0-9]+)*", "package slug")
    fixture = spec["fixture"]
    if fixture is not None:
        string(fixture, "fixture")
        if fixture not in FIXTURES or FIXTURES[fixture][0] != shape:
            raise Refusal("FIXTURE_SCOPE", "unknown fixture or incorrect fixture shape")

    brief = spec["brief"]
    fields(brief, "path dest title sha256")
    string(brief["path"], "brief source")
    if PurePosixPath(brief["path"]).name in MANIFESTS | GENERATED | {"package.json"}:
        raise Refusal("BRIEF_NAME", "reserved file cannot be used as a brief")
    relative(brief["dest"])
    if brief["dest"] not in BRIEF_NAMES[shape]:
        raise Refusal("BRIEF_NAME", "brief destination does not match package shape")
    string(brief["title"], "brief title")
    validate_pin(brief["sha256"])

    if spec["brief_path"] is not None:
        path = Path(string(spec["brief_path"], "brief_path"))
        if not path.is_absolute() or shape == "relay":
            raise Refusal("REGISTRATION_PATH", "brief_path must be absolute and seat-shaped")
    paths(spec["manifest_order"])
    follow = spec["follow_on"]
    if follow is not None:
        if shape == "relay":
            raise Refusal("SPEC_FIELDS", "relay cannot carry follow_on")
        fields(follow, "path sha256")
        string(follow["path"], "follow_on source")
        if PurePosixPath(follow["path"]).name in EXCLUDED | MANIFESTS:
            raise Refusal("EXCLUDED_INPUT", "reserved artifact cannot be used for follow-on")
        validate_pin(follow["sha256"])

    relay = spec["relay"]
    if shape == "relay":
        fields(relay, "base_commit branch direct_pins")
        validate_commit(relay["base_commit"])
        pattern(relay["branch"], r"six/[a-z0-9]+(?:[-/][a-z0-9]+)*", "relay branch")
        paths(relay["direct_pins"])
    elif relay is not None:
        raise Refusal("SPEC_FIELDS", "seat requires null relay")

    if not isinstance(spec["inputs"], list) or not isinstance(spec["inventory"], dict):
        raise Refusal("SPEC_VALUE", "inputs must be an array and inventory must be an object")
    for dest, pin in spec["inventory"].items():
        relative(dest)
        validate_pin(pin)
        input_role(dest, fixture=fixture)
        if dest == brief["dest"]:
            raise Refusal("INVENTORY_COLLISION", f"input would replace the brief at {dest}")
    for entry in spec["inputs"]:
        kind = entry.get("kind") if isinstance(entry, dict) else None
        if kind not in ("file", "evidence", "tree", "git-tree"):
            raise Refusal("SPEC_VALUE", "unknown input kind")
        fields(entry, "kind path dest commit" if kind == "git-tree" else "kind path dest")
        dest = relative(entry["dest"], root=kind in ("tree", "git-tree"))
        if kind != "git-tree":
            string(entry["path"], "input source")
        else:
            relative(entry["path"], root=True)
        if has_launch_part(dest) or has_launch_part(entry["path"]):
            raise Refusal("EXCLUDED_INPUT", "explicit launch path")
        if kind == "git-tree":
            validate_commit(entry["commit"])
        elif kind == "tree" and PurePosixPath(entry["path"]).name in EXCLUDED:
            raise Refusal("EXCLUDED_INPUT", "registration artifact named as tree source")
        elif kind in ("file", "evidence"):
            if shape == "seat-build" and fixture is None and (
                dest == "baseline" or dest.startswith("baseline/")
            ):
                raise Refusal("BASELINE_SOURCE", f"baseline requires a tree input at {dest}")
            input_role(dest, fixture=fixture, kind=kind, source=entry["path"])

    manifest_rules(spec)
    return spec


def input_role(dest, *, fixture, kind=None, source=None):
    name = PurePosixPath(dest).name
    source_name = PurePosixPath(source).name if source is not None else name
    if has_launch_part(dest):
        raise Refusal("EXCLUDED_INPUT", f"launch artifact {dest}")
    if name in MANIFESTS or dest in GENERATED or source_name in MANIFESTS:
        raise Refusal("INVENTORY_COLLISION", f"reserved output or manifest source at {dest}")
    if fixture is None and (name in EXCLUDED or source_name in EXCLUDED):
        raise Refusal("EXCLUDED_INPUT", f"registration artifact {dest}")
    evidence_pattern = r"EVIDENCE-.+\.(?:md|json)" if fixture is None else r"EVIDENCE-.+\.md"
    evidence_name = re.fullmatch(evidence_pattern, name)
    if kind == "evidence" and not evidence_name:
        raise Refusal("EVIDENCE_NAME", f"prior deliverable requires EVIDENCE-*.md at {dest}")
    if fixture is None and kind == "file" and (
        name.startswith("EVIDENCE-") or source_name.startswith("EVIDENCE-")
    ):
        raise Refusal("EVIDENCE_NAME", f"declare prior deliverable with evidence kind at {dest}")


def manifest_rules(spec):
    shape = spec["shape"]
    brief = spec["brief"]["dest"]
    required = set(spec["inventory"])
    if shape != "relay" and spec["fixture"] is None and any(
        path.partition("/")[0] == RECEIPT for path in required
    ):
        raise Refusal("INVENTORY_COLLISION", f"reserved output at {RECEIPT}")
    if shape == "relay":
        primary = TREE
    else:
        primary = GRADE if shape == "seat-grade" else BASELINE
        if shape == "seat-grade" or brief not in EXCLUDED or spec["fixture"] is not None:
            required.add(brief)
        if spec["follow_on"] is not None:
            required.add("follow-on.json")
        if spec["brief_path"] is not None:
            required.add("status.txt")

    order = spec["manifest_order"]
    if MANIFESTS.intersection(order):
        raise Refusal("MANIFEST_REFERENCE", f"forbidden manifest reference in {primary}")
    if len(order) != len(required) or set(order) != required:
        reason = "GRADE_COVERAGE" if shape == "seat-grade" else "MANIFEST_COVERAGE"
        raise Refusal(reason, f"{primary} must cover its exact eligible file set")
    plans = {primary: (order, "")}

    if shape == "relay":
        direct = spec["relay"]["direct_pins"]
        if len(direct) > 32:
            raise Refusal("RELAY_PIN_CAP", "dryrun-pins.sha256 allows at most 32 direct entries")
        if (len(direct) != len(set(direct)) or not {brief, TREE}.issubset(direct)
                or not set(direct).issubset(required | {brief, TREE})):
            raise Refusal("RELAY_PIN_SET", "direct pins must be unique and include the brief and tree manifest")
        plans[PINS] = (direct, f"six-jobs/{spec['package']}/")
    return plans


def filesystem_path(directory, source):
    path = directory / source
    if has_launch_part(str(path.resolve())):
        raise Refusal("EXCLUDED_INPUT", "source resolves inside a launch artifact")
    return path


def read_file(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode):
            raise Refusal("INPUT_TYPE", f"expected a regular file at {path}")
        return File(stream.read(), bool(mode & 0o111))


def source_skipped(name, *, directory, package_tree):
    if not directory and name in EXCLUDED:
        return True
    if not package_tree:
        return False
    if fnmatchcase(name, "*.bak*"):
        return True
    if directory:
        return name == "__pycache__"
    return name.endswith(".pyc")


def scan_tree(root, *, source=False, historical=False, package_tree=False):
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise Refusal("INPUT_TYPE", f"expected a real directory at {root}")
    pending = [root]
    found = {}
    while pending:
        for path in sorted(pending.pop().iterdir()):
            mode = path.lstat().st_mode
            directory = stat.S_ISDIR(mode)
            if source and directory and launch_part(path.name):
                continue
            if source and not historical and (directory or stat.S_ISREG(mode)) and (
                source_skipped(path.name, directory=directory, package_tree=package_tree)
            ):
                continue
            if directory:
                pending.append(path)
            else:
                dest = relative(path.relative_to(root).as_posix())
                found[dest] = read_file(path)
    return found


class Git:
    def __init__(self, clone):
        self.clone = clone.resolve(strict=True)
        if not self.clone.is_dir():
            raise Refusal("GIT_CLONE", "expected an existing clone directory")
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith("GIT_") or key in {"GIT_SSH", "GIT_SSH_COMMAND", "GIT_ASKPASS"}
        }
        self.env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
        top = self.run("rev-parse", "--show-toplevel").decode().rstrip("\n")
        if Path(top).resolve() != self.clone:
            raise Refusal("GIT_CLONE", "must supply the clone root")

    def run(self, command, *args, data=None, index=None, git_dir=None, config=()):
        env = dict(self.env)
        if index is not None:
            env["GIT_INDEX_FILE"] = str(index)
        location = [f"--git-dir={git_dir}"] if git_dir is not None else []
        try:
            process = subprocess.run(
                ["git", "-c", "core.hooksPath=/dev/null", "--literal-pathspecs", *config,
                 *location, command, *args],
                cwd=self.clone, env=env, input=data, capture_output=True, timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise Refusal("GIT_FAILED", f"could not complete git {command}") from None
        if process.returncode:
            raise Refusal("GIT_FAILED", f"git {command} exited {process.returncode}")
        return process.stdout

    def commit(self, value):
        full = self.run("rev-parse", "--verify", f"{value}^{{commit}}").decode().strip()
        if not full.startswith(value):
            raise Refusal("GIT_COMMIT", "value must name the commit by object ID")
        return full


def git_entries(git, commit, prefix, *, recursive=False, git_dir=None):
    options = ["-z", "-r"] if recursive else ["-z"]
    raw = git.run("ls-tree", *options, commit, "--", *([prefix] if prefix else []), git_dir=git_dir)
    for entry in raw.split(b"\0")[:-1]:
        header, path = entry.split(b"\t", 1)
        mode, kind, oid = header.decode("ascii").split(" ")
        yield mode, kind, oid, path.decode("utf-8")


def read_git_tree(git, commit, prefix, *, source=False, historical=False, package_tree=False, git_dir=None):
    if prefix:
        metadata = list(git_entries(git, commit, prefix, git_dir=git_dir))
        if len(metadata) != 1 or metadata[0][1] != "tree" or metadata[0][3] != prefix:
            raise Refusal("GIT_TREE", f"expected a Git directory at {prefix}")
    found = {}
    for mode, kind, oid, name in git_entries(git, commit, prefix, recursive=True, git_dir=git_dir):
        *parents, basename = name.split("/")
        if source and any(launch_part(part) for part in parents):
            continue
        if source and not historical and package_tree and any(
            source_skipped(part, directory=True, package_tree=package_tree) for part in parents
        ):
            continue
        if kind != "blob" or mode not in ("100644", "100755"):
            raise Refusal("INPUT_TYPE", f"unsupported Git tree entry {name}")
        if source and not historical and source_skipped(basename, directory=False, package_tree=package_tree):
            continue
        dest = relative(name[len(prefix) + 1:] if prefix else name)
        found[dest] = File(git.run("cat-file", "blob", oid, git_dir=git_dir), mode == "100755")
    return found


def inventory_exact(expected, observed):
    if expected != observed:
        missing = ", ".join(sorted(expected - observed))
        extra = ", ".join(sorted(observed - expected))
        raise Refusal("INVENTORY_MISMATCH", f"missing [{missing}], extra [{extra}]")


def collect_inputs(spec, directory, git):
    collected = {}
    evidence_provenance = []
    fixture = spec["fixture"]
    for item in spec["inputs"]:
        kind, source, target = (item[key] for key in ("kind", "path", "dest"))
        package_tree = target.partition("/")[0] in {"baseline", "candidate"}
        if kind == "git-tree":
            if git is None:
                raise Refusal("GIT_CLONE", "git-tree input requires --clone")
            tree = read_git_tree(git, git.commit(item["commit"]), source,
                                 source=True, historical=fixture is not None, package_tree=package_tree)
        elif kind == "tree":
            tree = scan_tree(filesystem_path(directory, source), source=True,
                             historical=fixture is not None, package_tree=package_tree)
        else:
            tree = {"": read_file(filesystem_path(directory, source))}

        for path, file in tree.items():
            dest = "/".join(part for part in (target, path) if part)
            input_role(dest, fixture=fixture, kind=kind, source=source if not path else None)
            name = PurePosixPath(dest).name
            if fixture is None and name.startswith("EVIDENCE-"):
                if not re.fullmatch(r"EVIDENCE-.+\.(?:md|json)", name):
                    raise Refusal("EVIDENCE_NAME", f"invalid evidence filename at {dest}")
                evidence_provenance.append({
                    "staged_path": dest,
                    "sha256": file.sha256,
                    "source": {"kind": kind, "path": source, "dest": target},
                })
            if dest in collected:
                raise Refusal("INVENTORY_COLLISION", f"multiple sources for {dest}")
            collected[dest] = file
    inventory_exact(set(spec["inventory"]), set(collected))
    for dest, file in collected.items():
        if file.sha256 != spec["inventory"][dest]:
            raise Refusal("INPUT_HASH", f"input hash differs at {dest}")
    return collected, sorted(evidence_provenance, key=lambda entry: entry["staged_path"])


def manifest_bytes(files, order, prefix):
    return "".join(f"{files[path].sha256}  {prefix}{path}\n" for path in order).encode("utf-8")


def assemble(root, spec, directory, git):
    brief = spec["brief"]
    source = filesystem_path(directory, brief["path"])
    files, evidence_provenance = collect_inputs(spec, directory, git)
    files[brief["dest"]] = read_file(source)
    follow = spec["follow_on"]
    if follow is not None:
        file = read_file(filesystem_path(directory, follow["path"]))
        if file.sha256 != follow["sha256"]:
            raise Refusal("INPUT_HASH", "follow-on.json hash differs")
        orders = read_json(file.data)
        if not isinstance(orders, dict):
            raise Refusal("FOLLOW_ON", "follow-on must contain a JSON object")
        if "brief_path" in orders and (
            spec["brief_path"] is None or orders["brief_path"] != spec["brief_path"]
        ):
            raise Refusal("REGISTRATION_PATH", "follow-on brief_path must match the absolute spec path")
        files["follow-on.json"] = file
    if spec["brief_path"] is not None:
        files = {"status.txt": File(b"RUNNING\n"), **files}

    plans = manifest_rules(spec)
    for name, (order, prefix) in plans.items():
        files[name] = File(manifest_bytes(files, order, prefix))
    for name in files:
        if any(parent.as_posix() in files for parent in PurePosixPath(name).parents):
            raise Refusal("INVENTORY_COLLISION", f"file blocks directory for {name}")

    root.mkdir()
    for name, file in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(file.data)
        target.chmod(0o755 if file.executable else 0o644)
    expected = dict(spec["inventory"])
    expected[brief["dest"]] = brief["sha256"]
    for name in set(files) - expected.keys():
        expected[name] = files[name].sha256
    return source, expected, plans, evidence_provenance


def verify_fixture(fixture, actual):
    fingerprint = hashlib.sha256()
    for path, file in sorted(actual.items()):
        fingerprint.update(path.encode("utf-8") + b"\0" + bytes.fromhex(file.sha256))
    if fingerprint.hexdigest() != FIXTURES[fixture][1]:
        raise Refusal("FIXTURE_SCOPE", f"output differs from the frozen {fixture} bytes")


def verify_package(spec, source, expected, plans, actual):
    inventory_exact(set(expected), set(actual))
    brief = spec["brief"]
    staged = actual[brief["dest"]]
    first_line = staged.data.partition(b"\n")[0].removesuffix(b"\r")
    if first_line != brief["title"].encode("utf-8") or staged.sha256 != brief["sha256"]:
        raise Refusal("BRIEF_IDENTITY", "staged brief title or SHA-256 differs")
    if staged.sha256 != read_file(source).sha256:
        raise Refusal("BRIEF_IDENTITY", "original brief SHA-256 changed during staging")

    for path, file in actual.items():
        if file.sha256 != expected[path]:
            raise Refusal("PARITY_HASH", f"output hash differs at {path}")
    for name, (order, prefix) in plans.items():
        if actual[name].data != manifest_bytes(actual, order, prefix):
            raise Refusal("MANIFEST_PARITY", f"pins disagree with verified files in {name}")
    if spec["fixture"] is not None:
        verify_fixture(spec["fixture"], actual)


BRIEF_TOKEN = re.compile(
    r"`(?P<quoted>[^`\n]+)`|(?P<url>[\w+.-]+://[^\s`<>]+)"
    r"|(?P<bare>[^\s`<>\[\](){},;!?=\"'|]+)"
)
PATH_WORD = re.compile(r"[\w.@+-]+(?:/[\w.@+~ -]+)*/?")
COUNT_CLAIM = re.compile(
    r"\b(\d+(?:,\d{3})*)\s+(?:(?:regular|pinned|manifest)\s+)?"
    r"(files?|pins?|entr(?:y|ies)|lines?)\b",
    re.I,
)
COUNT_AFTER = re.compile(
    r"[ \t]*(?:(?:tree|directory|manifest)\s+)?"
    r"(?:[:=(]\s*|(?:contains?|has|holds|lists|covers|pins|with|totals?)\s+)",
    re.I,
)
COUNT_BEFORE = re.compile(
    r"\s+(?:(?:are|listed|pinned)\s+)?"
    r"(?:in|under|beneath|from|for|(?:listed|pinned)\s+in)\s+"
    r"(?:the\s+)?(?:(?:staged|tree|directory|manifest)\s+)*",
    re.I,
)
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
SENTENCE = re.compile(r"(?<=[.!?])(?:\s|$)+|\n\s*\n|\n\s*(?=[*-]\s|\d+\.\s)")
REPLAY_ACTION = re.compile(
    r"\b(?:re-?play(?:s|ed|ing)?|re-?submit(?:s|ted|ting)?|re-?claim(?:s|ed|ing)?)\b",
    re.I,
)
REPLAY_OBJECT = re.compile(r"\b(?:payments?|claims?|submissions?)\b", re.I)
REPLAY_DIRECTIVE = re.compile(
    r"(?:^[\s>*+\d.`)-]*|\bthen\s+|[,:]\s+)re-?(?:play|submit|claim)(?:ing)?\b"
    r"|\b(?:must|should|shall|required|need(?:s)? to|check|verify|ensure|attempt|try|test)\b",
    re.I,
)
REPLAY_PROHIBITION = re.compile(
    r"\b(?:never|do not|don't|must not|should not|shall not)\s+re-?(?:play|submit|claim)\b",
    re.I,
)
FIXTURE_ONLY = re.compile(
    r"\b(?:only|solely|exclusively)\s+(?:(?:on|with|using|against|uses?)\s+)?"
    r"(?:the\s+)?(?:fixtures?(?:[ /-]+(?:test\s+)?data)?|test[ -]+(?:data|fixtures?))\b"
    r"|\b(?:fixture|test)[ -]only\b"
    r"|\b(?:limited|restricted|confined)\s+to\s+(?:fixtures?|fixture data|test data)\b"
    r"|\b(?:fixtures?|fixture[ /-]+(?:test\s+)?data|test[ -]+data)\s+only\b",
    re.I,
)
NO_PAYMENT = re.compile(
    r"\bno\s+(?:actual|real(?:[ -]world)?|live)\s+payments?\b"
    r"|\b(?:never|not|cannot)\s+(?:\w+\s+){0,4}(?:actual|real(?:[ -]world)?|live)\s+payments?\b",
    re.I,
)


def prefix_match(path, staged):
    parts = path.split("/")
    for alternate in ("/".join(parts[1:]), f"{parts[0]}/{path}"):
        if alternate in staged:
            return alternate
    return None


def brief_paths(brief, staged, roots):
    """Yield tree-relative references with their source spans for count binding."""
    for match in BRIEF_TOKEN.finditer(brief):
        if match["url"] is not None:
            continue
        quoted = match["quoted"]
        token = quoted if quoted is not None else match["bare"].strip("*").rstrip(".:")
        token = re.sub(r":\d+(?::\d+)?(?:-\d+)?$", "", token)
        explicit = token.startswith("./")
        path = token.removeprefix("./").rstrip("/")
        if (not PATH_WORD.fullmatch(path) or any(
            part in {"", ".", ".."} or part.startswith("~") for part in path.split("/")
        )):
            continue
        first = path.partition("/")[0]
        if (path in staged or explicit or
                ("/" in token and (first in roots or quoted is not None or prefix_match(path, staged))) or
                (quoted is not None and "." in path)):
            end = match.end()
            if quoted is None and match["bare"].endswith(":"):
                end -= 1
            yield path, match.start(), end


def check_brief_counts(brief, references, files, directories):
    claims = list(COUNT_CLAIM.finditer(brief))
    checked = set()
    for path, start, end in references:
        manifest = path in files and (path.endswith(".sha256") or "manifest" in path.rpartition("/")[2].lower())
        if path not in directories and not manifest:
            continue
        for claim in claims:
            if claim.end() <= start:
                bound = COUNT_BEFORE.fullmatch(brief[claim.end():start])
            elif end <= claim.start():
                bound = COUNT_AFTER.fullmatch(brief[end:claim.start()])
            else:
                continue
            if not bound or (not manifest and claim[2].lower() not in {"file", "files"}):
                continue
            actual = len(files[path].data.splitlines()) if manifest else directories[path]
            # A decimal with more digits than the observed count cannot match.
            # Compare the normalized text so even very large claims refuse by name.
            expected = claim[1].replace(",", "").lstrip("0") or "0"
            if expected != str(actual):
                raise Refusal("BRIEF_COUNT_MISMATCH", f"{path}: brief claims {expected}, staged count is {actual}")
            checked.add((path, claim.start()))
    return len(checked)


def check_grade_inputs(spec, files, staged, referenced_roots):
    follow = files.get("follow-on.json")
    mapping = read_json(follow.data).get("grade_inputs", {}) if follow else {}
    if not isinstance(mapping, dict):
        raise Refusal("GRADE_INPUT_COVERAGE", "grade_inputs must be an object")
    roots = referenced_roots if spec["shape"] == "seat-grade" else set()
    missing = roots - {key.rstrip("/") for key in mapping}
    if missing:
        raise Refusal("GRADE_INPUT_COVERAGE", f"grade_inputs omits {', '.join(sorted(missing))}")
    checked = len(roots)
    for value in mapping.values():
        if isinstance(value, str) and value.startswith("package:"):
            path = value.removeprefix("package:").rstrip("/")
            if path not in staged:
                raise Refusal("GRADE_INPUT_COVERAGE", f"grade_inputs names missing package path {path!r}")
            checked += 1
    return checked


def brief_sections(brief):
    heading, lines, fence = "preamble", [], None
    for number, line in enumerate(brief.splitlines()):
        marker = FENCE.match(line)
        if fence is not None:
            if (marker and marker[1].startswith(fence) and not marker[2].strip()):
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        title = HEADING.match(line)
        if title and number == 0 and re.match(r"^ {0,3}#\s", line):
            continue
        if title or (lines and lines[-1].strip() and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line)):
            label = title[1] if title else lines.pop().strip()
            yield heading, "\n".join(lines)
            heading, lines = label, [label + "."]
        else:
            lines.append(line)
    yield heading, "\n".join(lines)


def check_replays(brief):
    checked = 0
    for heading, body in brief_sections(brief):
        sentences = SENTENCE.split(body)
        if not any(REPLAY_ACTION.search(sentence) and REPLAY_OBJECT.search(sentence)
                   and REPLAY_DIRECTIVE.search(sentence) and not REPLAY_PROHIBITION.search(sentence)
                   for sentence in sentences):
            continue
        if not any(FIXTURE_ONLY.search(sentence) and NO_PAYMENT.search(sentence)
                   for sentence in sentences):
            raise Refusal("REPLAY_UNCLARIFIED", f"{heading}: specify fixture-only replay and no real payment")
        checked += 1
    return checked


def brief_check(spec, files):
    brief_file = files[spec["brief"]["dest"]]
    brief = brief_file.data.decode("utf-8")
    directories = {}
    for path in files:
        for parent in PurePosixPath(path).parents:
            if parent != PurePosixPath("."):
                name = parent.as_posix()
                directories[name] = directories.get(name, 0) + 1
    staged = files.keys() | directories.keys()
    roots = {path for path in directories if "/" not in path}
    references = list(brief_paths(brief, staged, roots | {"baseline", "candidate", "parent-candidate"}))
    paths = {path for path, _, _ in references}
    for path in sorted(paths - staged):
        alternate = prefix_match(path, staged)
        if alternate is not None:
            raise Refusal("BRIEF_PATH_PREFIX", f"{path} is missing; staged path is {alternate}")
        raise Refusal("BRIEF_PATH_MISSING", f"{path} is absent from the staged tree")
    checks = {
        "paths": len(paths),
        "counts": check_brief_counts(brief, references, files, directories),
        "grade_inputs": check_grade_inputs(spec, files, staged, {path.partition("/")[0] for path in paths} & roots),
        "replay": check_replays(brief),
    }
    manifest = GRADE if spec["shape"] == "seat-grade" else BASELINE
    return {
        "tool": "staging-automator",
        "package": spec["package"],
        "brief_sha256": brief_file.sha256,
        "manifest": manifest,
        "manifest_sha256": files[manifest].sha256,
        "brief_check": {
            "result": "pass",
            **{name: {"result": "pass", "checked": count} for name, count in checks.items()},
        },
    }


def rename_new(source, destination):
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise Refusal("OUTPUT_ATOMIC", "no atomic no-replace rename available")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        code = ctypes.get_errno()
        if code == errno.EEXIST:
            raise Refusal("OUTPUT_EXISTS", "destination already exists")
        raise Refusal("OUTPUT_ATOMIC", os.strerror(code))


def remote_tip(git, url, ref):
    report = git.run("ls-remote", "--refs", "--", url, ref).decode().splitlines()
    if not report:
        return None
    if len(report) == 1:
        oid, _, name = report[0].partition("\t")
        if name == ref:
            return oid
    raise Refusal("RELAY_REMOTE", "unexpected remote ref response")


def push_ref(git, url, remote, lease, update):
    # A private remote name with an explicit push URL avoids pushInsteadOf
    # rewrites and leaves the caller's remote-tracking refs untouched.
    config = ("-c", f"remote.{remote}.url={url}", "-c", f"remote.{remote}.pushurl={url}")
    git.run("push", "--no-mirror", "--no-follow-tags", "--recurse-submodules=no",
            f"--force-with-lease={lease}", "--", remote, update, config=config)


def rollback_relay(git, remote, url, ref, commit):
    if remote_tip(git, url, ref) == commit:
        push_ref(git, url, remote, f"{ref}:{commit}", f":{ref}")
    if remote_tip(git, url, ref) == commit:
        raise Refusal("RELAY_RECOVERY", "created commit still occupies the remote ref")


def publish_relay(git, remote, scratch, spec, actual, source, expected, plans):
    relay = spec["relay"]
    base = git.commit(relay["base_commit"])
    job = f"six-jobs/{spec['package']}"
    ref = f"refs/heads/{relay['branch']}"
    fetch = git.run("remote", "get-url", "--all", remote).decode().splitlines()
    push = git.run("remote", "get-url", "--push", "--all", remote).decode().splitlines()
    if len(fetch) != 1 or fetch != push:
        raise Refusal("RELAY_REMOTE", "single matching fetch and push URLs required")
    url = fetch[0]
    if re.match(r"^[A-Za-z][A-Za-z0-9+-]*::", url):
        raise Refusal("RELAY_REMOTE", "explicit Git remote helpers are unsupported")
    if "://" in url:
        try:
            endpoint = urlsplit(url)
        except ValueError:
            raise Refusal("RELAY_REMOTE", "invalid remote URL") from None
        if (endpoint.password is not None or endpoint.query or endpoint.fragment
                or (endpoint.scheme in {"https", "http"} and endpoint.username is not None)):
            raise Refusal("RELAY_REMOTE", "use transport configuration without credentials in the URL")
    if git.run("ls-remote", "--get-url", "--", url).decode().rstrip("\n") != url:
        raise Refusal("RELAY_REMOTE", "resolved fetch URL would be rewritten again")
    if remote_tip(git, url, ref) is not None:
        raise Refusal("RELAY_BRANCH_EXISTS", f"{ref} already exists")

    parent = list(git_entries(git, base, "six-jobs"))
    if any(kind != "tree" for _, kind, _, _ in parent) or list(git_entries(git, base, job)):
        raise Refusal("RELAY_BASE_COLLISION", f"base has an occupied destination at {job}")
    index = scratch / "index"
    git.run("read-tree", base, index=index)
    records = []
    for name, file in actual.items():
        oid = git.run("hash-object", "-w", "--stdin", "--no-filters", data=file.data).decode().strip()
        mode = "100755" if file.executable else "100644"
        records.append(f"{mode} {oid}\t{job}/{name}\0".encode("utf-8"))
    git.run("update-index", "-z", "--index-info", data=b"".join(records), index=index)
    tree = git.run("write-tree", index=index).decode().strip()
    run_id = secrets.token_hex(16)
    message = f"Stage {spec['package']}\n\nStaging run {run_id}"
    commit = git.run("commit-tree", tree, "-p", base, "-m", message).decode().strip()
    verify_package(spec, source, expected, plans, read_git_tree(git, commit, job))

    push_remote = f"stage-{run_id}"
    try:
        push_ref(git, url, push_remote, f"{ref}:", f"{commit}:{ref}")
        fresh = scratch / "fresh"
        git.run("clone", "--no-local", "--no-checkout", "--single-branch", "--no-tags",
                "--branch", relay["branch"], "--", url, str(fresh))
        git_dir = fresh / ".git"
        tip = git.run("rev-parse", "--verify", ref, git_dir=git_dir).decode().strip()
        if tip != commit:
            raise Refusal("RELAY_TIP", "fresh clone tip differs from the created commit")
        verify_package(spec, source, expected, plans, read_git_tree(git, tip, job, git_dir=git_dir))
    except (Refusal, OSError, UnicodeError, KeyboardInterrupt) as failure:
        try:
            rollback_relay(git, push_remote, url, ref, commit)
        except (Refusal, OSError, UnicodeError, KeyboardInterrupt):
            raise Refusal("RELAY_RECOVERY", f"could not confirm cleanup of {ref} at {commit}") from None
        reason = failure.reason if isinstance(failure, Refusal) else type(failure).__name__
        raise Refusal("RELAY_PARITY", f"{reason}; this run's commit no longer occupies {ref}") from None
    return commit, base


def relay_report(spec, actual, commit, base):
    package = spec["package"]
    branch = spec["relay"]["branch"]
    job = f"six-jobs/{package}"
    counts = f"{len(actual)} files, {len(spec['relay']['direct_pins'])} direct pins"
    print(f"Relay {'fresh-clone parity verified' if commit else 'local plan verified'} for {job} ({counts})")
    print(f"\nOffer draft\nSix, staging is ready for {package}.\n"
          f"Branch: {branch}\nCommit: {commit or 'pending --execute'}\nBase: {base}\n"
          f"Brief: {job}/{spec['brief']['dest']}\n"
          f"Verify from the clone root with {job}/{PINS} "
          f"(SHA-256 {actual[PINS].sha256}).\n"
          f"Verify {TREE} from {job}/ (SHA-256 {actual[TREE].sha256}).")


def stage(args):
    spec = load_spec(args.spec)
    shape = spec["shape"]
    if args.execute:
        if (shape != "relay" or args.output is not None or args.clone is None
                or args.remote is None or spec["fixture"] is not None):
            raise Refusal("CLI_MODE", "execute requires a live relay spec, --clone and --remote only")
        pattern(args.remote, r"[A-Za-z0-9_][A-Za-z0-9_.-]*", "remote name")
        output = None
    else:
        if args.output is None or args.remote is not None:
            raise Refusal("CLI_MODE", "local mode requires --output and accepts no remote")
        output = args.output.parent.resolve(strict=True) / args.output.name
        if os.path.lexists(output):
            raise Refusal("OUTPUT_EXISTS", "destination already exists")
        if spec["brief_path"] is not None:
            brief_path = Path(spec["brief_path"])
            expected_brief = output / spec["brief"]["dest"]
            if brief_path.name != expected_brief.name or brief_path.parent.resolve() != output:
                raise Refusal("REGISTRATION_PATH", "brief_path must identify the emitted seat brief")

    git = Git(args.clone) if args.clone is not None else None
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=output.parent if output else None) as temp:
        scratch = Path(temp)
        job = scratch / "job"
        source, expected, plans, evidence_provenance = assemble(job, spec, args.spec.absolute().parent, git)
        actual = scan_tree(job)
        verify_package(spec, source, expected, plans, actual)
        if shape != "relay" and spec["fixture"] is None:
            receipt = brief_check(spec, actual)
            receipt["evidence_provenance"] = evidence_provenance
            with (job / RECEIPT).open("xb") as stream:
                stream.write((json.dumps(receipt, indent=2) + "\n").encode("utf-8"))
        commit = None
        base = spec["relay"]["base_commit"] if shape == "relay" else None
        if args.execute:
            commit, base = publish_relay(git, args.remote, scratch, spec, actual, source, expected, plans)
        else:
            rename_new(job, output)

    if shape == "relay":
        relay_report(spec, actual, commit, base)
    else:
        print(f"Verified {len(actual)} files at {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--clone", type=Path)
    parser.add_argument("--remote")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        stage(args)
    except Refusal as failure:
        print(f"REFUSED {failure}", file=sys.stderr)
        return 1
    except FileNotFoundError as failure:
        print(f"REFUSED MISSING_INPUT: {failure.filename}", file=sys.stderr)
        return 1
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        print("REFUSED INVALID_ENCODING: invalid UTF-8 or JSON input", file=sys.stderr)
        return 1
    except OSError as failure:
        print(f"REFUSED IO_ERROR: {failure.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
