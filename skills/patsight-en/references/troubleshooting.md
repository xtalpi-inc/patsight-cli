# Look here first when something breaks

Find your symptom below. Every entry says **what it is** and **what to do next**; do not find out by trial and error.

## Key problems

### The error contains `HTTP 401`

The key was revoked, expired, or is not the right one.

**What to do**: stop and tell the user to recreate the key in the user center of the PatSight web page, then set `PATSIGHT_API_KEY` again.

**What not to do**: do not retry. A key does not recover by itself; a retry returns the same result and hides the real reason. Do not switch back to account and password either: that is the user's call about their credentials.

### The error contains `HTTP 403`

The key may be valid, but this user has no permission for this endpoint or resource (the target folder, for example).

**What to do**: treat it as a permission problem and report the requested resource (folder id / job id) and the operation to the user; for a write operation, confirm the current key has the corresponding API permission.

**What not to do**: do not retry, bypass the endpoint, or directly tell the user to recreate the key.

### `FAIL: PATSIGHT_API_KEY is not set`

The variable is not in the environment.

**What to do**: have the user create a key and set the environment: use `export PATSIGHT_API_KEY="xak_…"` in Linux/macOS or `$env:PATSIGHT_API_KEY = "xak_…"` in PowerShell. Note that `export` / `$env:` only affects the current shell; to survive across sessions, write it into the shell configuration / user environment. The self-check reads only the current shell environment, not `.env`; `.env` only applies to the CLI itself.

### `FAIL: PATSIGHT_API_KEY does not start with xak_`

It holds a token from another system (an OPS token, a GitHub token, and so on).

**What to do**: replace it with a key issued by the PatSight user center. The server uses this prefix to pick the authentication path; a wrong prefix is verified as a JWT and then returns 401.

## Service unavailable

### `HTTP 503` / retryable status / timeout

PatSight or the service verifying the key behind it is temporarily unavailable. This is a different thing from a broken key: a 503 means the server **cannot decide**, not that it **decided the key is invalid**.

**What to do**: for read requests used by queries and exports, the CLI retries 429, 500, 502, 503, 504 and network errors with backoff up to the limit (default 5 times); if it still fails, report the original error and say this is a service-side problem and the key was not touched. Edit writes are not retried; handle them by the edit result `status`.

**What not to do**: do not have the user recreate the key because of a 503. That is wasted work, and it happens again while the outage lasts.

## Editing existing data

### An edit returns `status` `confirm_required`

This is a preview, not a failure, and nothing was written. **What to do**: show `changed_fields` to the user and rerun the same command with `--yes` after approval. **Do not**: add `--yes` before approval or treat the preview target as already changed.

### An edit returns `status` `result_unknown`

The write timed out, hit 429/5xx, or returned a non-JSON response. **The write may have applied.** **What to do**: re-read the current value with `structure list` or `activity list` and tell the user. **Do not**: retry the same write or assume it did not apply because no response arrived.

### An edit returns `status` `readback_failed` or `readback_mismatch`

The write response says success, but readback failed or disagrees with the request. **What to do**: re-read the target and confirm the current value; if it differs, it is usually concurrent editing or server normalization, so give both values to the user. **Do not**: blindly retry the write.

### An edit returns `status` `write_failed`

The server rejected the write, commonly due to 4xx, authentication or validation. **What to do**: follow the original error; for authentication failures see the `HTTP 401` / `HTTP 403` sections. **Do not**: retry unchanged; fix the target, arguments or permission first.

### A plain structure command says to use `structure edit-iupac`

The target job's `action` contains 2, 6 or 26, so it is an IUPAC environment job (including pure-structure jobs). The plain structure route does not update the IUPAC name, so the CLI refuses the write. **What to do**: use `structure edit-iupac`; only the task owner can write through it. **Do not**: force a write through the plain structure route.

### `structure edit-iupac` fails with an IUPAC-task or owner error

Only the task owner can edit IUPAC structures; shared users can read but cannot bypass this through the plain structure route. **What to do**: give the task id and operation to the owner; handle permission issues as `HTTP 403`. **Do not**: retry with a plain structure command.

## Job problems

### `Job not finished`

`result` and `export` do not wait for the job, and the job is still running.

**What to do**: go back to `status` polling and wait until `status` settles on `done` / `completed` / `success` / `finished`, then fetch the result or export. Poll every 30-60 seconds.

### `status` stays at `submitted` or `unknown`

This is normal right after submission (the server has not started yet), and a large file with many pages is slow anyway.

**What to do**: keep waiting, every 30-60 seconds. If it is still `submitted` after more than half an hour, give the `job_id` to the user to check on the web page and do not resubmit.

### `status` is `failed` / `error` / `cancelled` / `canceled` / `timeout`

All five are terminal failures (the same set as in SKILL.md). **What to do**: read the `detail` field in the output first; that is the reason the server gave. Then decide whether to resubmit.

Common causes: the PDF is a scan without a text layer, the page range exceeds the real page count, or the file itself is damaged.

### `Unknown job_type` / export format errors

`--job-type` is misspelled, or `--format` does not match the job type.

**What to do**: `--job-type` takes one of the six values in SKILL.md. For a format error, resend with one of the values listed in the error; when unsure, **omit `--format`** and let the CLI use the default for that type.

### The exported table is empty

The job finished but nothing was extracted.

**What to do**: first confirm `--job-type` matches the actual job: exporting a job that only did IUPAC with `structure` is naturally empty. Then confirm the pages covered by `--pages` really contain the target content.

## Installation and command-line environment

### `patsight-cli` is not on PATH, or only the executable is installed

Prefer downloading the release package for your platform from the release page (the Windows x64 zip, or the macOS arm64/x64 or Linux x64 tar.gz), extract it, and add the folder containing the executable to PATH. The executable is `patsight-cli.exe` on Windows and `patsight-cli` on macOS/Linux. Use `pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"` only when you need the Python library or local development.

## Windows and PowerShell

### `bash` is not recognized

Native Windows PowerShell has no bash. Run the equivalent self-check with `preflight.ps1`:

```powershell
powershell -ExecutionPolicy Bypass -File "<directory of this file>\..\scripts\preflight.ps1"
```

### `powershell ... preflight.ps1` is blocked by the execution policy

Bypass the policy for this one process: `powershell -ExecutionPolicy Bypass -File "<absolute path>\preflight.ps1"`. Do not change the machine-wide policy; this runs a local self-check only.

## Errors from the command itself

### `error: the following arguments are required: ...`

A required parameter is missing. `status` / `result` / `export` all need `--job-id`; `submit` needs `--pdf-path`.

### `patsight-cli: error: unrecognized arguments: --api-key`

The CLI is too old and has no key mode.

**What to do**: upgrade to the latest version, then run the self-check again to confirm the version. The invocation and the version requirement are in `SKILL.md`; do not assemble the path yourself.

### Want the full error while diagnosing

`--verbose` is a global parameter and goes before the subcommand: `patsight-cli --verbose status --job-id <id>`. The CLI's own log does not print request headers (measured: 0 hits of the key on the connection failure path), but still scan with `grep xak_` before pasting: log content changes with dependency upgrades and that guarantee is not ours to keep.

## Other first-phase capabilities

### `image extract` reports a missing file or `has no extension`

The image path is wrong, or the file has no extension. **What to do**: use an existing image with an extension, for example `.png`. Formats follow the existing web endpoint (currently png/jpg/jpeg/webp/bmp). **Do not**: work around the check by assembling requests or retrying the same wrong path.

### `image extract` returns an unparseable image or no structure

The server could not recognize a structure in the image. **What to do**: try once more with a clearer, white-background image with the structure centered; if it still fails, give the user `image_path` and the server `message`. **Do not**: retry the same image repeatedly or treat it as a key problem.

### `structure search` finds nothing

Task search or structure matching returned 0 rows. **What to do**: confirm the SMILES is a substructure query and that the target really contains it; confirm the scope (your own jobs or one `--folder-id`). `match_count` 0 is a normal result, and a header-only CSV is still written by default. **Do not**: this version has no exact or similarity matching, so do not emulate it with other commands; do not treat `patent list --searched-smiles` as a structure-match list.

### `structure search` reports `Invalid SMILES` or a substructure query failure

The keyword task list returned a business error, or one job's structure query failed. **What to do**: a task-list failure exits immediately; give the user the original error and check the SMILES. A single-job failure is recorded under `errors`, and the other jobs' results are still written. **Do not**: ignore `errors` and conclude from a 0-match result.

### `activity list` reports `--value must be numeric`

`--value-op lt/le/gt/ge` was used with a non-numeric `--value`. **What to do**: numeric comparisons accept only numbers, for example `--value 100`; split an expression such as `> 100` into `--value-op gt --value 100`. The original `qualitative_value_signal` is preserved and is not reinterpreted for you.

### `patent list --name` does not find a target

This version's content search covers only `title` and `abstract`; `file_name` / `remarks` are also accepted but are not content search. There is no `target`, alias or multi-target search. **What to do**: search words in the title or abstract; if the user is looking for target fields, say this version does not support it and do not invent a field name.

### Archiving to a shared folder or setting a remark returns `HTTP 403`

This is a write operation. The key may be valid but lack the permission for that endpoint. **What to do**: confirm the current key has write permission, or ask the user to recheck it in the user center; report the `folder_id` / `task_id` and the operation. **Do not**: retry or bypass it with other endpoints.
