# Install the patsight skill into your agent

This file is for an agent to read. The user will ask you to install patsight by following the instructions; the four steps below are what you do. On Windows without Python, download the release zip from the README's Windows executable section and add its folder to PATH first; when Python is available, either installation path works.

The Chinese version of this file is `INSTALL.md`, and the Chinese skill is `skills/patsight/`. The two skills are the same content in two languages: install one, not both.

## Windows executable (no Python required)

If the user has `patsight-cli-<version>-windows-x64.zip`, the CLI and skill files are in the same package; no pip, git or Python is needed:

1. Unzip to e.g. `C:\Tools\patsight-cli`; you should see `patsight-cli.exe` and `skills\`.
2. Add that folder to the user `PATH`; in the current PowerShell window you can temporarily set `$env:Path = "C:\Tools\patsight-cli;$env:Path"`, or change it permanently in Windows environment settings or with:
   ```powershell
   $dir = 'C:\Tools\patsight-cli'
   $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
   $newPath = if ($userPath) { "$userPath;$dir" } else { $dir }
   [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
   ```
   Open a new terminal after changing PATH.
3. Set the key: in the current window use `$env:PATSIGHT_API_KEY = "xak_..."`. Alternatively write `PATSIGHT_API_KEY=xak_...` into `.env` in the directory where you run the command (or one of its parents); when running from the unzipped folder, that is the folder itself (do not commit `.env`). Note that the self-check reads the environment only, not `.env`; if you only use `.env`, set the environment temporarily for the self-check or skip it.
4. Then use step 2 below to copy the skill and step 3 to run `preflight.ps1`.

See the Windows executable section of the README for the full download and checksum instructions.

## 1. Find your own skills directory

The path differs per client. Use the one that applies to you:

| Client | Usual location |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Other agents with skill support | the skills / plugins directory documented by that agent |

If unsure, check your own documentation. Do not guess a path and drop the files there.

## 2. Copy this directory over whole

Linux / macOS (or Git Bash on Windows):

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

Windows PowerShell when bash is unavailable:

```powershell
$dir = '<your skills directory>'
if (-not $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)) { throw "skills directory does not exist, confirm the path first" }
if (-not (Test-Path -LiteralPath 'skills/patsight-en' -PathType Container)) { throw "run this from the repository root or the unzipped release: skills/patsight-en not found" }
$target = Join-Path $dir 'patsight-en'
if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
Copy-Item -LiteralPath 'skills/patsight-en' -Destination $target -Recurse -Force
```

**Do not skip the guards.** Run the block without replacing the placeholder and `DIR` is the literal `<your skills directory>`, so the `-d` check fails and stops. Without that check the command would happily run and delete a location you did not intend.

The second guard checks the source. `rm -rf` runs first, so if the source is not under the repository root, `cp` fails after the old version has already been deleted, and you end up with neither. Confirm the source exists before deleting.

Delete first, do not `cp -r` over the top: when the target already exists, `cp -r` copies into `patsight-en/patsight-en` and the old SKILL.md stays where it was, so you keep reading the previous version.

When the copy is done you should have `<your skills directory>/patsight-en/SKILL.md`. `references/` and `scripts/` must be copied along, SKILL.md uses them.

## 3. Self-check

Linux / macOS (or Git Bash):

```bash
bash "<your skills directory>/patsight-en/scripts/preflight.sh"
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File '<your skills directory>\patsight-en\scripts\preflight.ps1'
```

It checks three things: whether `patsight-cli` runs, whether its version satisfies the requirement written in `SKILL.md`, and whether the key looks like `xak_…`. The self-check reads the current environment only, not `.env`; the CLI itself does read `.env`.

The key is read from `PATSIGHT_API_KEY` only, never from a command line parameter: a key in a parameter ends up in shell history. If the user only uses `--api-key`, have them set the environment once for the self-check (`export` in Linux/macOS, `$env:PATSIGHT_API_KEY = "xak_…"` in PowerShell).

The self-check inspects the local environment only and makes no network calls. Whether the key really works only shows on the first real call. So once it passes, if the user has a PDF at hand, submitting one small file for real is a good check; if there is none, do not invent one.

## 4. Tell the user the result

Cover three things: which path it was installed to, whether the self-check passed, and anything the user has to handle (the CLI is not installed, the version is wrong, no key is set).

Never print the key text.

## When it will not install

| What the self-check reports | Cause | What to have the user do |
|---|---|---|
| `patsight-cli is not on PATH` | not installed, or installed into another environment | with Python: `pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"`; on Windows without Python, download the release zip and add its folder to PATH |
| version does not satisfy the requirement | an old version, whose parameters do not match | upgrade to the latest version, then rerun the self-check |
| `PATSIGHT_API_KEY is not set` | the environment variable is missing | create a key in the user center of the PatSight web page; use `export PATSIGHT_API_KEY="xak_…"` in Linux/macOS or `$env:PATSIGHT_API_KEY = "xak_…"` in PowerShell. The CLI also reads `.env`, but the self-check reads the environment only |
| `does not start with xak_` | a token from another system was filled in | switch to a key issued by the PatSight user center |

## Installing by hand (for a human)

If you do not want the flow above, clone the repository and copy `skills/patsight-en/` to the target directory yourself, then run `<your skills directory>/patsight-en/scripts/preflight.sh` (or `preflight.ps1` in Windows PowerShell) once to confirm. After that, `SKILL.md` is the usage document.

## Installing the test version

If main does not have this skill or API key support yet, install from the release branch. The branch below is only valid during the test period; delete this section after merging to main:

```bash
git clone -b feature/api-key https://github.com/xtalpi-inc/patsight-cli.git
pip install "git+https://github.com/xtalpi-inc/patsight-cli.git@feature/api-key"
```

The `@feature/api-key` is not optional when installing the CLI. Without it you may get an old version and the self-check reports a version mismatch; after the merge use the default install command.
