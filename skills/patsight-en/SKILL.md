---
name: patsight-en
description: Use patsight-cli to submit patent PDFs to PatSight for structure, activity, reaction and IUPAC extraction, then poll progress, fetch results and export tables; also for chemical structure image recognition, title/abstract patent search, substructure search, multi-activity filtering, and editing existing structures, IUPAC names and biological/ADMET activity records. Use when the user mentions PatSight, patent extraction, patent search, structure recognition, structure search, editing structures or activity data, or bulk extraction of compound and activity data from patent PDFs. Call patsight-cli only; do not assemble HTTP requests yourself.
metadata:
  patsight-cli: ">=0.3,<0.4"
---

# PatSight

PatSight extracts compound structures, biological activity, reactions and IUPAC names from patent PDFs into structured tables. Extraction runs asynchronously on the server: **after submit returns a job_id you must poll**; the result never arrives immediately.

## Prerequisites

1. `patsight-cli` is installed and its version satisfies `metadata.patsight-cli`. If not, prefer the release package for your system (Windows x64, macOS arm64/x64, Linux x64): extract it and add the folder containing the executable to PATH; no Python is needed. Use the command below when you need the Python library or local development:

   ```bash
   pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"
   ```

2. `PATSIGHT_API_KEY` is set in the environment (looks like `xak_…`). The user creates the key in the user center of the PatSight web page. The CLI loads `.env` automatically, but the self-check script reads the current shell environment only.

Run the self-check once. The script lives in `scripts/` next to this SKILL.md, so call it by absolute path: your working directory is the user's project directory and `scripts/preflight.sh` will not find the file. Use `preflight.sh` on Linux/macOS or Git Bash:

```bash
bash "<directory of this file>/scripts/preflight.sh"
```

On native Windows PowerShell, use `preflight.ps1`:

```powershell
powershell -ExecutionPolicy Bypass -File "<directory of this file>\scripts\preflight.ps1"
```

The self-check inspects the local environment only and makes no network calls. Whether the key actually works only shows on the first real call.

## The four main flows

These four cover a new PDF extraction. Searching already submitted patents, recognizing structure images, finding substructures and filtering activities are covered under "Other first-phase capabilities" below; editing existing data is under "Editing existing data".

### 1. Submit

```bash
patsight-cli submit --pdf-path ./US1234567B2.pdf --job-type structureAndActivity
```

It prints JSON; take `job_id` from it. For a batch, call it once per file in a loop. Do not merge several files into one request.

`--job-type` decides what is extracted:

| job-type | What is extracted | Backend action |
|---|---|---|
| `structureAndActivity` | structure + biological activity (the usual choice) | `0` |
| `structure` | structure only | `2` |
| `iupac` | IUPAC name only | `6` |
| `iupacAndStructure` | IUPAC + structure | `26` |
| `reaction` | reaction | `1` |
| `structureAndActivityReaction` | structure + activity + reaction | `0,1` |

`structure` (action 2) is a pure-structure job, but like actions 6 and 26 it lives in the IUPAC environment. Editing an existing structure with the plain `structure edit` command is rejected; use `structure edit-iupac` instead.

Use `--pages` for partial documents, for example `--pages '1-5,7'`; for composite job types separate page groups with a semicolon: `--pages '1-5;9-12'`. Omit it to extract the whole document.

### 2. Poll progress

```bash
patsight-cli status --job-id <job_id>
```

The `status` field in the output:

- Done: `done` / `completed` / `success` / `finished`.
- Failed: `failed` / `error` / `cancelled` / `canceled` / `timeout`.
- In progress: **any status outside the two groups above**, including `unknown` (the server has not reported a status yet) and any status added later. **Keep waiting**; do not treat it as a failure and do not resubmit.

On failure, read the `detail` field first: that is the reason the server gave.

Poll every 30-60 seconds. Patent documents usually take minutes; more pages take longer.

### 3. Fetch the result

```bash
patsight-cli result --job-id <job_id>
```

It downloads the export file into `--workdir` (default `~/.local/share/patsight-cli/output` on Linux/macOS, `%LOCALAPPDATA%\patsight-cli\output` on Windows) and prints a JSON summary to stdout. The summary carries statistics and file paths.

`result` does not wait for the job either: an unfinished job fails with `Job not finished`. Confirm with `status` first, then fetch.

### 4. Export the file only

```bash
patsight-cli export --job-id <job_id>
```

`export` does not wait for the job either, same as `result`; it only skips the statistics summary. Both report `Job not finished` while the job is unfinished.

For an HTML summary that can be shown to a person directly, run `report`:

```bash
patsight-cli report --job-id <job_id> -o patsight_report.html
```

The `--format` default of `result` and `export` follows the job type (csv for structure and IUPAC jobs, xlsx for reaction), and the supported formats are also restricted by the job type. Pass `--format xlsx` explicitly when you need a specific format.

## Other first-phase capabilities

This CLI version adds no PatSight backend endpoints. All capabilities below reuse existing APIs. Structure search is substructure only; it does not do exact or similarity matching, and there is no full target search.

### 5. Search existing jobs by keyword

```bash
patsight-cli patent list --name "GLP-1" --name-field title --fetch-all
```

`--name` is the keyword. With `--name-field` set to `title` or `abstract`, it searches title and abstract; `file_name` and `remarks` are also accepted, but they are not content search. It searches only the current user's jobs. To search one shared folder, add `--folder-id <id>`; only one folder at a time. `data.task_info` in the JSON output is the job list.

This version has no target, alias or multi-target search. If nothing is found, do not assume the keyword is wrong; first check whether the content you want exists only in target fields (this version does not search them).

### 6. Recognize a chemical structure image

```bash
patsight-cli image extract --image-path ./structure.png
```

Uploads synchronously and returns the recognized structures; no job submission or polling. It defaults to `label=molvision`. In the JSON output, `data` is a list of structures with fields such as `smiles` and `sdf_str`. Supported formats follow the existing web endpoint (currently png/jpg/jpeg/webp/bmp); the file must have an extension.

### 7. Search patents by substructure

```bash
patsight-cli structure search --smiles "c1ccccc1" -o hits.csv
```

It first finds candidate jobs with `searched_smiles`, then fetches matching structures from each job's `/structures?sub_structure=...`. The CSV has one row per matching molecule (all positions for that molecule are in `pos_infos`) and carries `task_id`, `file_name`, `smiles`, `sdf_str`, page, coordinates and `pos_infos` provenance; `output_path` in stdout is the actual file. Without `-o`, it writes under `--workdir` as `patsight_structure_search_<timestamp>.csv`. With no matches it still writes a header-only CSV and `match_count` is 0.

Add `--folder-id <id>` for a shared folder. It is substructure search only; there is no exact or similarity switch, so do not emulate one with other parameters.

### 8. Inspect and filter multiple activities

```bash
patsight-cli activity list --task-id 123 --model EGFR --parameter IC50 --unit nM --value-op lt --value 100 -o activities.csv
```

It fetches all biological activities for the job (`--data-type admet` for ADMET) and expands them locally into one row per assay. `--model`, `--parameter` and `--unit` are case-insensitive substring matches. When `--value-op` is `lt/le/gt/ge`, `--value` must be numeric and is compared against `qualitative_value`. The original value, `qualitative_value_signal`, unit and source are preserved in the output. Add `-o` to write a CSV; without it only JSON is printed.

### 9. Job source, export and shared folders

```bash
patsight-cli patent detail --task-id 123
patsight-cli patent editors --task-id 123
patsight-cli patent export --zip --fetch-all -o patents.zip
patsight-cli shared-folder patents add --folder-id 456 --task-id 123
patsight-cli patent remark set --task-id 123 --remark "reviewed"
```

Use `--fetch-all` with local filters on `patent list` and `patent export`, so all pages are fetched instead of only the first. Archiving to a shared folder and setting remarks are writes: first confirm the current key has the corresponding API permission. Treat 403 as a permission problem and do not retry. Managing folder members and creating, renaming or deleting folders is outside this skill.

## Editing existing data

Structure, IUPAC and activity edits are writes. The order is fixed: read the target, preview, get user approval, re-read before writing, write, read back. Do not combine preview and write, and do not add `--yes` before the user has approved.

### Find the record to edit

```bash
patsight-cli structure list --task-id 123
patsight-cli activity list --task-id 123 --data-type bio
```

Each `structure list` row gives `mol_id`, `property_id` and `iupac_name`. Each `activity list` row gives `property_id` and `assay_id`; use that row's `property_id` to find the matching `mol_id` in `structure list`. Use `--data-type admet` for ADMET records instead of guessing from the bio view.

### Preview only first

```bash
patsight-cli structure edit --task-id 123 --mol-id 456 --smiles "CCO"
patsight-cli structure edit-compound --task-id 123 --mol-id 456 --property-id 789 --data-type bio --smiles "CCO"
patsight-cli structure edit-iupac --task-id 123 --mol-id 456 --iupac-name "ethanol"
patsight-cli activity edit --task-id 123 --mol-id 456 --property-id 789 --assay-id 101 --data-type bio --value "12"
```

In non-interactive runs, including agent calls, a command without `--yes` prints only the preview, reports `status` as `confirm_required`, exits with code 2, and performs no write. In a terminal it asks `y/N`; add `--interactive` to read the confirmation from stdin explicitly. **Do not add `--yes` on the first call.**

Show the preview's `changed_fields` to the user; for `structure edit-compound`, also explain that the shared structure changes both the bioactivity and ADMET views. After the user explicitly approves, rerun the same target and command with `--yes`. The CLI reads the target again immediately before writing and compares it with this run's preview; it does not persist the previous preview across invocations. Preview again before confirming if the target has changed, and do not force the write.

What each command covers:

- `structure edit`: page structures of non-IUPAC jobs (no IUPAC actions 2, 6 or 26), subject to task or shared access. IUPAC environment jobs (action contains 2, 6 or 26) are rejected; use `structure edit-iupac`. Action 2 is a pure-structure job and lives in that environment too.
- `structure edit-compound`: the compound's shared structure. `--data-type bio|admet` only selects the view; the preview's `impact` says both views change.
- `structure edit-iupac`: IUPAC name and structure, writable only by the task owner. With only `--iupac-name`, the CLI validates the name and generates the structure through the existing name-to-SMILES endpoint. With only `--smiles`, the server regenerates the name; the preview says the old name will not be kept.
- `activity edit`: changes only supplied values among `bioassay_model`, `measurement_parameter`, `unit` and `qualitative_value`; the other fields keep their current values. `--data-type` must match the record's actual type.

This version edits existing records only; it does not add or delete structures, IUPAC names or activity records, and does not edit fields the API does not expose. Use the returned `status` to judge the write:

| `status` | Meaning | What to do |
|---|---|---|
| `written` | The write succeeded and readback matched | Done; report the result |
| `confirm_required` | Preview only; nothing was written | Show the preview; rerun with `--yes` after approval |
| `cancelled` | The user declined the prompt | No write; ask the user first |
| `write_failed` | The server rejected the write (4xx, authentication, and so on) | Report the error; do not retry unchanged |
| `result_unknown` | Timeout, 5xx, 429 or a non-JSON write response; the write may have applied | **Do not retry the write**; re-read the current value with `structure list` / `activity list` first |
| `readback_failed` / `readback_mismatch` | The write response succeeded but readback failed or differed | Re-read and tell the user; do not blindly retry the write |

Edit writes are never retried automatically. If the user has not approved, the target changed after preview, or the outcome is uncertain, do not rerun with `--yes` on your own.

## How to tell what failed

Look at one thing only: **is this a credential problem or a service problem**. Match the key substrings in the table below, never whole sentences: the error text changes, the substrings do not.

| Symptom | Meaning | What to do |
|---|---|---|
| The error contains `HTTP 401` | the key is invalid or revoked | Stop and tell the user to recreate the key in the user center and set `PATSIGHT_API_KEY` again. **Do not retry**; a retry fails the same way |
| The error contains `HTTP 403` | the key may be valid, but it lacks permission for this endpoint or resource | Treat it as a permission problem: report the `folder_id` / `task_id` and the operation to the user. **Do not retry**, bypass the endpoint, or tell the user to recreate the key |
| A query or export request contains `HTTP 503` / `500` / `502` / `504` / `429`, or a timeout | PatSight or the service verifying the key is temporarily unavailable | Read requests for queries and exports are retried with backoff by the CLI up to the limit (default 5 times); report the outage if it still fails. Edit writes are not retried; handle them by the edit result `status` |
| An edit result has `status` `result_unknown` / `readback_failed` / `readback_mismatch` | The write may have applied, or it succeeded but readback is unreliable | Do not retry the write; re-read the current value and give the difference to the user |
| The error contains `Job not finished` | the job is still running | Go back to `status` polling |

After the CLI’s internal retries finish, do not retry manually; if an outer loop retries other commands, report the original error to the user after 3 consecutive failures.

## Boundaries

- Handle one PDF per call. For a batch, loop and record every `job_id`.
- Do not guess download URLs or assemble API paths yourself: `result` and `export` already put the file on local disk.
- Do not resubmit the same file "to be safe": a duplicate submission consumes organization credits again.
- Full parameter reference: `references/commands.md`. When stuck: `references/troubleshooting.md`.
- This version supports title/abstract keyword search, substructure search, CLI-local activity filtering, and editing existing structure and activity records through existing APIs. Do not promise exact or similarity structure search, target search, adding or deleting structures or activity records, or editing fields the API does not expose, and do not assemble HTTP requests to work around the CLI.
