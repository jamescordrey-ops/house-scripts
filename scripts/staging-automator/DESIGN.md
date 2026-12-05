# Package staging design

James approved this work in chat on November 17, 2026, at about 22:58 EST. See inputs/EVIDENCE-TONIGHT.md. Five's 23:14 ruling scopes the historical fixture exception.

## CLI

```text
python3 tool/stage_package.py SPEC --output NEW_DIRECTORY [--clone CLONE]
python3 tool/stage_package.py SPEC --execute --clone CLONE --remote REMOTE
```

The first form assembles and verifies a new local directory. In relay mode, the directory is the job folder itself. Its repository path is `six-jobs/<package>/`. The command prints the plan and the offer draft. A preview labels the commit as pending. Seat mode prints the verified package location. The second form is relay-only and publishes one branch, verifies it in a fresh clone, then prints the offer draft with the commit ID. It has no local output path. `--remote` names a remote in the supplied clone. Its single push and fetch URLs must agree. The clone supplies Git identity and transport configuration. It must be an existing clone root. The program invokes Git only with that root as its working directory, including commands addressed to the fresh verification clone.

The program is a single Python 3.9+ standard-library script for the two Linux routes. Local publication requires a filesystem that supports Linux's atomic no-replace rename. Git is required for Git inputs and relay execution. The program has no posting, registration, or landing integration.

## JSON schema, version 1

Objects take exactly the listed keys. Duplicate keys and unknown keys are refused. Required fields take explicit nulls where allowed. Arrays preserve order. Strings are UTF-8. Output paths use canonical relative POSIX syntax and exclude control characters, backslash, dot and dot-dot components, and Git metadata components. A path prefix can use the empty string for the package root. Filesystem source paths can be absolute or relative to the spec directory. Git source paths use the same relative syntax as output paths. All SHA-256 pins are 64 lowercase hex digits.

| Field | Type and meaning |
| --- | --- |
| `version` | Integer 1 |
| `shape` | `relay`, `seat-build`, or `seat-grade` |
| `package` | Lowercase hyphen-separated slug |
| `fixture` | Null, `bf5-relay`, or `bf6-seat`. Historical local replay only. Binds the complete final byte inventory to an immutable fingerprint. |
| `brief` | Object with `path` (filesystem source), `dest` (root filename), `title` (nonempty first line), and `sha256`. Relay uses `brief.md`, seat build uses `brief.md` or `build-brief.md`, seat grade uses `grade-brief.md`. |
| `brief_path` | Null or an absolute path identifying the emitted seat brief. A path enables registration-shaped staging and must identify the CLI output's brief. |
| `inputs` | Array of source descriptors below. Each regular file has one destination. |
| `inventory` | Object mapping every input destination (from `inputs` only) to its SHA-256. Used independently of source enumeration. |
| `follow_on` | Null or `{"path": string, "sha256": string}` for exact source JSON object bytes emitted as `follow-on.json`. Seat only. |
| `manifest_order` | Ordered array of all paths the primary manifest must cover. |
| `relay` | Null for seat, otherwise `{"base_commit": string, "branch": string, "direct_pins": [string, ...]}`. Base is a lowercase Git object ID or unambiguous abbreviation (7 to 64 hex digits). Branch is under `six/`. Direct pins use job-relative names. |

Each input descriptor has `kind`, `path`, and `dest`. The kinds are `file` and `evidence` (one filesystem file), `tree` (one filesystem directory), and `git-tree` (one directory in a commit, with an empty path selecting the commit root). Only `git-tree` adds a fourth field, `commit`, with the same syntax as the relay base. A Git tree input requires `--clone`. Tree input paths are expanded under their destination prefix. They skip launch directories. Live source walks also skip reserved registration artifact filenames. Live filesystem and Git walks apply the same exclusions under the `baseline` and `candidate` destination roots. Both additionally skip `__pycache__` directories, `*.pyc` files, and files and directories matching `*.bak*`. Tree inputs at other destinations keep those cache and backup paths. A spec that explicitly requests a reserved registration artifact as input is refused. Individual evidence is declared with the evidence kind. Evidence in a live input must use an `EVIDENCE-*.md` or `EVIDENCE-*.json` filename. Each evidence file is identified by its input entry and the path within that source. Evidence files may share a basename across input entries or at different paths within one source. Every staged path must still be unique.

## Assembly and verification

1. Parse and validate the schema, shapes, pins, and path roles. Collect source records in scratch, filtering directory exclusions. Verify the expanded inventory and each SHA-256 against the spec. Refuse ambiguous file/directory collisions and unsupported filesystem objects or Git entries. File bytes are copied unchanged. The executable bit is retained as a binary choice. Empty source directories carry no file bytes in this format.
2. Create the scratch job root. For registration-shaped seats write `status.txt` with `RUNNING\n` first. Assemble the declared inputs, brief and any follow-on. Build manifest lines as lowercase SHA-256, two spaces, path and LF. The primary manifest order is explicit. `BASELINE.sha256` covers seat build inputs, follow-on, status where applicable, and the root brief where eligible. `GRADE-INPUTS.sha256` covers the complete grade payload including its brief. `TREE-MANIFEST.sha256` covers relay inputs. `dryrun-pins.sha256` requires the root brief and tree manifest. Up to 30 additional direct input pins may be named. Its serialized paths include `six-jobs/<package>/` as in BF-5. Large trees are fully pinned under the tree-manifest entry. The file set is the declared inventory plus the brief and required generated files.
3. After all writes, reread the original brief and verify the staged brief's first line and SHA-256. Read the produced tree anew, check its exact file set and byte pins, and independently verify manifest readback. Historical replay also verifies the full fixture fingerprint over sorted UTF-8 path, NUL and binary SHA-256 for each file. The exception from Five permits only the two exact frozen file sets. A live spec cannot use fixture mode to publish a relay.
4. Local output uses a private scratch directory on the same filesystem as the destination and publishes the complete job with a single no-replace rename. The output parent must already exist. An existing destination is a refusal.
5. Execute uses a temporary Git index initialized from the named base. The base must have room for a new job path. Store raw blobs, write a tree and commit with the base as its sole parent, and verify the commit job tree before pushing. A random run identifier in the commit message distinguishes concurrent attempts. Push the commit to a previously absent branch using an explicit empty lease. Use a command-local remote with the same resolved URL to avoid updating tracking refs in the caller's clone. Fresh clone that URL with no checkout and inspect the cloned tree and raw blobs. This checks the branch tip, package inventory, pins and brief without clean or smudge filters. Git refs, the caller's worktree and the caller's index stay untouched locally. The only published ref is the requested branch.

## Seat brief checks

After byte and manifest verification, each live seat build and seat grade checks the brief against the verified scratch tree before the atomic rename.

| Refusal | What the tool checks |
| --- | --- |
| `BRIEF_PATH_MISSING`, `BRIEF_PATH_PREFIX` | Use `./` or a backticked relative path to identify a package reference explicitly. Bare paths under staged roots are also checked. A prefix refusal reports the existing path found by dropping or repeating the first segment. Absolute paths, URLs, and paths explicitly outside the tree such as `../external/file` are outside the check. |
| `BRIEF_COUNT_MISMATCH` | Bind a count directly to its directory or manifest. For example, write “2 files under `candidate/`” or “`GRADE-INPUTS.sha256` contains 4 pins.” A directory count includes its descendant files. A manifest count measures its lines. Suite pass counts depend on execution. |
| `GRADE_INPUT_COVERAGE` | On a seat grade, each referenced staged tree root must have a key in the staged follow-on's `grade_inputs` map. On either seat shape, each `package:<path>` value must resolve in the staged tree. |
| `REPLAY_UNCLARIFIED` | A payment, claim, or submission replay directive needs a sentence in its own Markdown section stating both the fixture or test data restriction and the absence of authorization for any real payment. A preamble statement cannot satisfy a later section. |

The prose check recognizes explicit path and count forms and common replay directive wording. Express staged input references directly so they can be checked mechanically.

On success the tool writes `STAGING-PASS.json` with `tool` (`staging-automator`), `package`, `brief_sha256`, `manifest`, `manifest_sha256`, `brief_check`, and `evidence_provenance`. The two hashes bind the verified brief and emitted primary manifest bytes. `brief_check.result` is `pass`, and each of its four class entries has a `result` of `pass` and an integer `checked`. The totals count distinct paths, bound count claims, required grade roots plus checked package values, and replay sections, respectively.

The `evidence_provenance` list has one entry per staged evidence file, sorted by `staged_path`. Each entry includes the staged path, the file's `sha256`, and a `source` object with the input entry's `kind`, `path`, and `dest` values. The list is empty when there is no evidence.

The receipt is a reserved root output for these seats. Both primary manifests exclude it by name, including `GRADE-INPUTS.sha256` for seat grades. The printed verified-file total counts the hash-walked tree before the receipt is generated. Relay staging and both historical fixture modes retain their existing output formats.

## Refusal and failure state

A named refusal exits nonzero and withholds the success report and offer. Scratch is removed on normal exits and handled failures. No partial local destination is published. Relay validation and local parity finish before the push. If push outcome or post-push parity fails, read back the remote ref and remove only this run's commit with an exact lease. If the remote cannot confirm the result, report `RELAY_RECOVERY` with the branch and commit so Five can reconcile it. Post-push parity necessarily has a window with the branch visible. Process termination that bypasses cleanup can leave scratch or a published branch. A failed Git run can leave unreachable objects in the supplied clone.

## Hard checks

| Check | Implementation |
| --- | --- |
| 1. Exclusions | `scan_tree`, `read_git_tree`, `input_role`, and `verify_fixture` enforce launch filtering, explicit artifact refusal, and the exact historical exception. |
| 2. No self-entry | `manifest_rules` defines the allowed coverage and sibling-manifest relationships, and `verify_package` checks every generated manifest. |
| 3. Grade coverage | `manifest_rules` requires the complete grade payload and `verify_package` checks the readback. |
| 4. Six's cap | `manifest_rules` rejects over 32, duplicates and missing aggregate or brief pins. |
| 5. Brief identity | `verify_package` compares the final bytes and title with the freshly reread original and the source pin. It also checks committed and cloned representations. |
| 6. Registration shape | `stage` validates the absolute brief path and `assemble` writes the RUNNING status first. |
| 7. Evidence names | `input_role` and `collect_inputs` enforce the evidence filename. `collect_inputs` records each evidence file's source and enforces unique staged paths. |
| 8. Inventory | `collect_inputs`, `assemble`, and `verify_package` check declared, generated, and observed inventories. Live seat-build baseline content must come from `tree` or `git-tree` inputs. `load_spec` refuses `file` and `evidence` inputs at `baseline` or under `baseline/` with `BASELINE_SOURCE` and names the destination. |
| 9. Parity | `verify_package` hash-walks scratch output. `publish_relay` checks the fresh clone tip and repeats byte and manifest verification there. |
| 10. Defaults | `load_spec` enforces exact field sets and types before assembly. |

## Defaults and byte parity

No spec field defaults. The CLI defaults to local assembly. The execution flag changes where the verified payload is emitted and how the offer identifies the commit. The assembled payload bytes are identical for the same eligible spec. Optional clone and remote arguments have no inferred repository or remote name and are required where used.

Parity covers every produced regular file's bytes, including every manifest, with path identity. All bytes in both frozen fixtures are reproducible. Git commit IDs and timestamps are not reproducible and are outside parity. Filesystem metadata, Git checkout transforms, and the relay offer text are outside the file byte comparison. The offer is generated from the staged package and reports the new commit on execution.
