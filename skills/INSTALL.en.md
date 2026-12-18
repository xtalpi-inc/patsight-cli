# Install the patsight skill into your agent

This file is for an agent to read. The user will ask you to install patsight by following the instructions; the four steps below are what you do.

The Chinese version of this file is `INSTALL.md`, and the Chinese skill is `skills/patsight/`. The two skills are the same content in two languages: install one, not both.

## 1. Find your own skills directory

The path differs per client. Use the one that applies to you:

| Client | Usual location |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Other agents with skill support | the skills / plugins directory documented by that agent |

If unsure, check your own documentation. Do not guess a path and drop the files there.

## 2. Copy this directory over whole

```bash
# Replace the placeholder with the real path, then run. The whole block runs in a subshell:
# when a guard fails only this script exits, not the interactive shell that ran it. The guards
# exist so an empty path errors out instead of deleting somewhere else: `rm -rf "$DIR/patsight-en"`
# with an empty DIR would delete /patsight-en.
bash -euo pipefail -c '
  DIR="$1"
  [ -n "$DIR" ] && [ -d "$DIR" ] || { echo "skills directory does not exist, confirm the path first"; exit 1; }
  [ -d skills/patsight-en ] || { echo "run this from the repository root: skills/patsight-en not found"; exit 1; }
  rm -rf -- "$DIR/patsight-en"
  cp -r skills/patsight-en "$DIR/patsight-en"
' _ "<your skills directory>"
```

**Do not skip the guards.** Run the block without replacing the placeholder and `DIR` is the literal `<your skills directory>`, so the `-d` check fails and stops. Without that check the command would happily run and delete a location you did not intend.

The second guard checks the source. `rm -rf` runs first, so if the source is not under the repository root, `cp` fails after the old version has already been deleted, and you end up with neither. Confirm the source exists before deleting.

Delete first, do not `cp -r` over the top: when the target already exists, `cp -r` copies into `patsight-en/patsight-en` and the old SKILL.md stays where it was, so you keep reading the previous version.

When the copy is done you should have `<your skills directory>/patsight-en/SKILL.md`. `references/` and `scripts/` must be copied along, SKILL.md uses them.

## 3. Self-check

```bash
bash "<your skills directory>/patsight-en/scripts/preflight.sh"
```

It checks three things: whether `patsight-cli` runs, whether its version satisfies the requirement written in `SKILL.md`, and whether the key looks like `xak_…`.

The key is read from `PATSIGHT_API_KEY` only, never from a command line parameter: a key in a parameter ends up in shell history. If the user only uses `--api-key`, have them export it once for the self-check.

The self-check inspects the local environment only and makes no network calls. Whether the key really works only shows on the first real call. So once it passes, if the user has a PDF at hand, submitting one small file for real is a good check; if there is none, do not invent one.

## 4. Tell the user the result

Cover three things: which path it was installed to, whether the self-check passed, and anything the user has to handle (the CLI is not installed, the version is wrong, no key is set).

Never print the key text.

## When it will not install

| What the self-check reports | Cause | What to have the user do |
|---|---|---|
| `patsight-cli is not on PATH` | not installed, or installed into another environment | `pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"` |
| version does not satisfy the requirement | an old version, whose parameters do not match | upgrade to the latest version, then rerun the self-check |
| `PATSIGHT_API_KEY is not set` | the environment variable is missing | create a key in the user center of the PatSight web page, then `export PATSIGHT_API_KEY="xak_…"` |
| `does not start with xak_` | a token from another system was filled in | switch to a key issued by the PatSight user center |

## Installing by hand (for a human)

If you do not want the flow above, clone the repository and copy `skills/patsight-en/` to the target directory yourself, then run `<your skills directory>/patsight-en/scripts/preflight.sh` once to confirm. After that, `SKILL.md` is the usage document.

## If you are installing the test version (before the merge into main)

Every command above installs from the main branch by default. During the test period main has neither this skill nor API Key support, so the default commands stop at "version does not satisfy the requirement": main is 0.1.2 while `SKILL.md` requires `>=0.2`. Carry the branch on every step in that case:

```bash
git clone -b feature/api-key https://github.com/xtalpi-inc/patsight-cli.git
pip install "git+https://github.com/xtalpi-inc/patsight-cli.git@feature/api-key"
```

The `@feature/api-key` is not optional when installing the CLI. Without it you get 0.1.2 from main, the self-check reports a version mismatch, and the "upgrade to the latest version" line in that error still points at the main address, so it never upgrades. Delete this section after the merge.
