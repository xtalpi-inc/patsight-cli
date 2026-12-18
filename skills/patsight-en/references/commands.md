# patsight-cli reference

Covers the four main flows (submit / status / result / export), report, title/abstract keyword search, MolVision, substructure search, multiple activities, job source/export, and shared-folder archiving and remarks. Folder and member management commands are not included. Apart from global parameters, which must come before the subcommand, the commands in this reference accept the common parameters below, so they are not repeated per command. Some commands require `--folder-id` or give it a different query scope; see the relevant section.

## Common parameters

| Parameter | Description |
|---|---|
| `--api-key` | PatSight API key. Equivalent to the `PATSIGHT_API_KEY` environment variable |
| `--account` / `--password` | The older account and password login. Not needed with a key |
| `--token` | An existing OPS token. Not needed with a key |
| `--workdir` | Download directory; default `~/.local/share/patsight-cli/output` on Linux/macOS, `%LOCALAPPDATA%\patsight-cli\output` on Windows |
| `--folder-id` | PatSight folder id. Most commands default to 0, shared-folder management commands require it, and `patent list` / `structure search` search your own jobs when it is omitted |
| `--verbose` | Global debug logging; must come before the subcommand |
| `--config` / `--profile` | The YAML config and the profile name inside it; must come before the subcommand |

In key mode the CLI does not log in, refresh, or persist credentials or tokens; it only puts the key on the request header, while job metadata and explicit exports may still be written locally. Do not configure the three credential kinds together: an explicit `--token` / `--account` / `--password` takes precedence over the `PATSIGHT_API_KEY` environment variable, while in other cases setting the environment key ignores the other configured credentials.

The CLI loads `.env` from the current working directory or one of its parents (it does not descend into subdirectories); the self-check script reads the current shell environment only. `--api-key` and `PATSIGHT_API_KEY` hand the CLI the same key. The self-check script reads only `PATSIGHT_API_KEY`, because a key on the command line ends up in shell history. If you only use `--api-key`, set the environment once for the self-check (`export` in Linux/macOS, `$env:PATSIGHT_API_KEY = "xak_…"` in PowerShell), or skip the self-check entirely: it is a convenience for diagnosing, not a runtime requirement.

## submit

```bash
patsight-cli submit --pdf-path <pdf> [--job-type <type>] [--pages <range>] [--remark <text>]
```

| Parameter | Description |
|---|---|
| `--pdf-path` | Path to the patent PDF, required |
| `--job-type` | Extraction type, see the table below. Default `structureAndActivity` |
| `--pages` | Page range. Single type `'1-5,7'`; composite types separated with semicolons `'1-5;9-12'`. Omit for the whole document |
| `--remark` | Remark, at most 139 characters, stored on the job |
| `--payload` / `--payload-file` | Hand over a complete JSON payload and bypass the parameters above |
| `--action` | Deprecated raw API action string, only for inspecting old jobs |

job-type values:

| Value | What is extracted |
|---|---|
| `structureAndActivity` | structure + biological activity |
| `structure` | structure only |
| `iupac` | IUPAC name only |
| `iupacAndStructure` | IUPAC + structure |
| `reaction` | reaction |
| `structureAndActivityReaction` | structure + activity + reaction |

Main fields in the JSON output:

| Field | Meaning |
|---|---|
| `job_id` | What status / result / export take afterwards |
| `task_id` | Server-side task id |
| `doc_only_id` / `doc_id` | Document identifier parsed from the upload URL |
| `job_type` / `api_action` | The type actually used and its API encoding |
| `status` | Initial status after submission |

## status

```bash
patsight-cli status --job-id <id> [--job-type <type>]
```

`--job-id` is required. `--job-type` is optional; when given, the matching view is queried.

Output fields:

| Field | Meaning |
|---|---|
| `job_id` | Job id |
| `status` | Lowercase status. The done and failed sets are defined in SKILL.md |
| `detail` | Failure reason or a message from the server; read this first on failure |
| `raw` | The raw server response, for diagnosis |

## result

```bash
patsight-cli result --job-id <id> [--job-type <type>] [--export-type <type>] [--format <fmt>]
```

Downloads the export file into `--workdir` and prints a JSON summary to stdout. The summary carries statistics and file paths.

The `--format` default follows the job type: `csv` for structure and IUPAC jobs, `xlsx` for reaction. The allowed formats are also restricted by the job type; a wrong one fails and lists the accepted values.

`--export-type` defaults by job type: `structureAndActivity` / `structureAndActivityReaction` use `bioactivity`, `structure` / `iupac` / `iupacAndStructure` use `structures`, and `reaction` uses `reactions`. Available values: `structureAndActivity` supports `bioactivity`, `admet`, `namedStructures`; `structureAndActivityReaction` additionally supports `reactions`; the other job types support only their matching type. An invalid combination errors and lists the available values.

## export

```bash
patsight-cli export --job-id <id> [--job-type <type>] [--export-type <type>] [--format <fmt>]
```

Exports the file only, without the statistics summary.

**This command does not wait**: an unfinished job reports `Job not finished: job_id=…, status=…` right away. Confirm with `status` first.

When `--job-type` cannot be inferred, the command explicitly asks you to pass `--job-type`.

## report

```bash
patsight-cli report --job-id <id> [-o <html path>]
patsight-cli report --from-json <saved result json> [-o <html path>]
```

Generates a self-contained HTML summary, written to `patsight_report.html` by default. Pick one source: fetch online, or generate offline from a JSON saved earlier by `result`.


## patent list

```bash
patsight-cli patent list [--name <keyword>] [--name-field <field>] [--fetch-all]
```

| Parameter | Description |
|---|---|
| `--name` | Keyword |
| `--name-field` | Keyword field: `file_name` / `remarks` / `title` / `abstract`. Content search supports only `title` and `abstract` |
| `--fetch-all` | Fetch all pages; use it for local filters and complete lists |
| `--folder-id` | Search one shared folder only; omit to search the current user's jobs |
| `--view` | Environment view: 0 main, 1 IUPAC |
| `--status` | Job status |
| `--page` / `--per-page` | Use for a single page; with `--fetch-all`, fetching starts at `--page` |
| `--sort-by` / `--sort-dir` | Sort field and direction (`asc` / `desc`) |
| `--searched-smiles` | Filter jobs by their `searched_smiles`; this is not a substructure match list |
| `--remark` / `--creator-email` / `--unfiled` / `--multi-folder` / `--last-operator` / `--last-operated-after` / `--last-operated-before` | Local filters; use with `--fetch-all` |

`data.task_info` in the JSON output is the job list and `data.count` is its size; with `--fetch-all`, `data.fetched_all` is true. This version has no target, alias or multi-target search.

## patent detail / editors

```bash
patsight-cli patent detail --task-id <id>
patsight-cli patent editors --task-id <id>
```

`detail` returns job details; `editors` returns users who changed the patent and their last operation times.

## patent export

```bash
patsight-cli patent export --zip --fetch-all -o patents.zip
```

Selects jobs with the `patent list` filters and builds a zip. `--zip` is required; `--no-editors` skips the editors API. `--export-type` and `--format` have the same meaning as in `result`.

## patent remark set

```bash
patsight-cli patent remark set --task-id <id> --remark "<text>"
```

Sets the user remark, up to 139 characters. An empty or omitted `--remark` clears it. This is a write operation and needs the current key to have the corresponding API permission.

## shared-folder patents

```bash
patsight-cli shared-folder patents add --folder-id <id> --task-id <id> [<id> ...]
patsight-cli shared-folder patents remove --folder-id <id> --task-id <id> [<id> ...]
```

Adds patents to or removes them from a shared folder. `--folder-id` and at least one `--task-id` are required. This is a write operation; managing members and creating, renaming or deleting folders is outside this skill.

## image extract

```bash
patsight-cli image extract --image-path <file> [--label molvision|patsight|iupac]
```

| Parameter | Description |
|---|---|
| `--image-path` | Chemical structure image path, required; the file must exist and have an extension |
| `--label` | Existing backend attribution label, default `molvision` |

It uploads synchronously, creates no job and needs no polling. The output keeps the backend JSON response; `data` is the structure list, mainly `smiles` and `sdf_str`. Supported formats follow the existing web endpoint (currently png/jpg/jpeg/webp/bmp). The CLI normalizes the upload filename to `image.<extension>`, because the backend treats filenames with multiple dots as invalid.

## structure search

```bash
patsight-cli structure search --smiles <SMILES> [-o hits.csv]
```

| Parameter | Description |
|---|---|
| `--smiles` | Substructure SMILES, required |
| `--folder-id` | Limit to one shared folder; omit to search the current user's jobs |
| `--view` | Environment view: 0 main, 1 IUPAC |
| `-o` / `--output` | CSV path; default is `patsight_structure_search_<timestamp>.csv` under `--workdir` |

It first finds jobs by `searched_smiles`, then calls each job's `/structures?sub_structure=<SMILES>`. It is substructure search only; no exact or similarity matching.

stdout fields:

| Field | Meaning |
|---|---|
| `smiles` | Query SMILES |
| `task_count` | Number of candidate jobs queried |
| `match_count` | Number of matching molecule rows |
| `output_path` | Actual CSV path |
| `errors` | List of `{task_id, error}` for individual job failures; key authentication failures are not swallowed here |

The CSV has one row per matching molecule, and `pos_infos` holds all positions for that molecule. Fields: `match_type`, `smiles`, `sdf_str`, `inchi`, `task_id`, `file_name`, `title`, `task_status`, `structure_record_id`, `property_id`, `structure_key`, `compound_number`, `page_idx`, `mol_idx`, `relative_rect`, `pos_infos`, `quality`, `duplicate_number`, `duplicate_count`. With no matches it still writes a header-only CSV.

## activity list

```bash
patsight-cli activity list --task-id <id> [filters] [-o activities.csv]
```

| Parameter | Description |
|---|---|
| `--task-id` | Job id, required |
| `--data-type` | `bio` (default) or `admet` |
| `--model` | Assay model, substring match, case-insensitive |
| `--parameter` | Measurement parameter, substring match |
| `--unit` | Unit, substring match |
| `--value-op` | `contains` (default) / `eq` / `ne` / `lt` / `le` / `gt` / `ge` |
| `--value` | Value to compare; must be numeric for `lt/le/gt/ge`, compared against `qualitative_value` |
| `-o` / `--output` | Optional CSV path; without it only JSON is printed |

It fetches all compounds and activities from `/task/<id>/compounds`, expands them locally into one row per assay, then applies filters. The original value, `qualitative_value_signal`, unit, assay conditions, source and structure are all preserved.

`rows` in stdout is the filtered records, `count` is the row count, and `source_error` appears only when fetching job detail failed (activity rows are kept with source fields empty). CSV fields: `task_id`, `file_name`, `title`, `compound_number`, `compound_id`, `smiles`, `assay_id`, `bioassay_location`, `bioassay_model`, `measurement_parameter`, `unit`, `qualitative_value`, `qualitative_value_signal`, `data_type`.
