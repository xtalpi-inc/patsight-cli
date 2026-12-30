# patsight-cli

patsight-cli  is a command-line tool used to submit and query PatSight patent PDF extraction tasks, and to edit existing structure and activity records. Users can perform operations such as logging in, task submission, status query, result retrieval, report generation, and data editing through the terminal. Tasks submitted via patsight-cli  will be synchronously added to PatSight's task list and consume the corresponding Credits points according to the rules.After the task is completed, users can either directly obtain the results via the CLI and continue with subsequent processing, or log in to the PatSight page for viewing and verification.

 Applicable scenarios include:

- Submit patent PDFs individually or in batches
- Obtain CSV results for subsequent analysis 
- Generate HTML reports that are easy to read and share
 
## Requirements

- **Python** 3.11 or newer is needed only for the Python package/source install or the Python library. The prebuilt executables bundle Python and need none.
- Network access to the configured PatSight host; the OPS host is needed only for account/password or token authentication (not API key mode)

---

## Installation

For normal CLI use, start with the prebuilt executable: it is the primary installation path and needs no Python. Use the Python package below when you need `import patsight_cli`, a Python-based integration, or local development.

### Prebuilt executables (recommended, no Python required)

Release builds publish standalone binaries for Windows, macOS and Linux. Pick the archive that matches your operating system and CPU, and verify it against `SHA256SUMS.txt`:

| Platform | Archive |
|---|---|
| Windows x64 | `patsight-cli-<version>-windows-x64.zip` |
| macOS Apple Silicon | `patsight-cli-<version>-macos-arm64.tar.gz` |
| macOS Intel | `patsight-cli-<version>-macos-x64.tar.gz` |
| Linux x64 | `patsight-cli-<version>-linux-x64.tar.gz` |

Download the newest archive for your platform and `SHA256SUMS.txt` from the [releases page](https://github.com/xtalpi-inc/patsight-cli/releases); pre-releases are marked there. Verify the archive before extracting it:

- **Windows PowerShell:** `(Get-FileHash -Algorithm SHA256 .\patsight-cli-<version>-windows-x64.zip).Hash.ToLower()`
- **macOS:** `shasum -a 256 patsight-cli-<version>-macos-arm64.tar.gz` (use `macos-x64` on Intel)
- **Linux:** `sha256sum patsight-cli-<version>-linux-x64.tar.gz`

Compare the printed digest, ignoring case, with the matching line in `SHA256SUMS.txt`.

**Windows x64**

1. Unzip to e.g. `C:\Tools\patsight-cli`; you should see `patsight-cli.exe` and `skills\`.
2. Add that folder to your `PATH`:
   ```powershell
   $dir = 'C:\Tools\patsight-cli'  # change to the folder you unzipped into
   $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
   $newPath = if ($userPath) { "$userPath;$dir" } else { $dir }
   [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
   ```
   Open a new terminal after changing PATH.

**macOS and Linux**

1. Extract into e.g. `~/.local/opt/patsight-cli` and add it to your `PATH`:

   ```bash
   mkdir -p "$HOME/.local/opt/patsight-cli"
   tar -xzf patsight-cli-<version>-macos-arm64.tar.gz -C "$HOME/.local/opt/patsight-cli"
   export PATH="$HOME/.local/opt/patsight-cli:$PATH"
   ```

   Replace `macos-arm64` in the filename with `macos-x64` for Intel Macs, or with `linux-x64` on Linux. Add the `export` line to `~/.zshrc` or `~/.bashrc` to keep it in new shells.

The release artifacts are not signed with an Apple Developer ID or a Windows code-signing certificate. Windows SmartScreen or macOS Gatekeeper may warn on the first run; allow it through the system prompt, or use the Python install below. Every archive contains `skills/`: follow `skills/INSTALL.md` or `skills/INSTALL.en.md`, and use `preflight.sh` on macOS, Linux or Git Bash, or `preflight.ps1` in Windows PowerShell. The binary reads `.env` from the current directory and its parent directories, and keeps its local database and exports under `%LOCALAPPDATA%\patsight-cli\` on Windows or `~/.local/share/patsight-cli/` elsewhere.

### Python package (for the library, integrations or development)

Use this when you need the Python library or a Python-based integration, when you are contributing to the project, or when no prebuilt executable matches your platform. CLI-only users on a supported platform should use the prebuilt executable above. After installation, both the `patsight-cli` command and `import patsight_cli` are available in that environment. The command below builds from source and requires Python 3.11 or newer.

**From GitHub**:

```bash
pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"
```

For a pre-release, install the matching tag instead of the default branch, replacing `<tag>` with the release tag:

```bash
pip install "git+https://github.com/xtalpi-inc/patsight-cli.git@<tag>"
```

**Editable install** (contributors or local development):

```bash
git clone https://github.com/xtalpi-inc/patsight-cli.git
cd patsight-cli
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .
```

**Using [uv](https://github.com/astral-sh/uv)** (optional):

```bash
cd patsight-cli
uv venv && source .venv/bin/activate
uv sync                 # editable install
uv sync --extra dev     # includes pytest
```

The pip package installs the CLI and Python library, not the files under `skills/`. To install the agent skills as well, use the release archive (which contains `skills/`), or clone this repository and follow `skills/INSTALL.md` or `skills/INSTALL.en.md`.

### Verify the installation

```bash
patsight-cli --version
patsight-cli --help
```

After a pip or source install, also check the library:

```bash
python -c "import patsight_cli; print(patsight_cli.__version__)"
```

If you see `ModuleNotFoundError: No module named 'patsight_cli'`, activate the same virtual environment where you installed the package, or use `python -m pip install ...` with that interpreter.

---

## Configuration and environment variables

Configure credentials and optional paths **before** using the PatSight client (CLI or library). You can use a `.env` file in the working directory or one of its parents, export variables in the shell, or pass arguments in code / CLI flags.

### Summary: required vs optional

| Name | Required | Notes |
|------|----------|--------|
| **PatSight authentication** | | |
| `PATSIGHT_OPS_ACCOUNT` or `PATSIGHT_ACCOUNT` | **Conditional** | Required for login **unless** you use a valid `PATSIGHT_TOKEN`, set `PATSIGHT_API_KEY`, or pass `--account` / constructor `account=`. |
| `PATSIGHT_OPS_PASSWORD` or `PATSIGHT_PASSWORD` | **Conditional** | Required for login **unless** you use a valid `PATSIGHT_TOKEN`, set `PATSIGHT_API_KEY`, or pass `--password` / constructor `password=`. |
| `PATSIGHT_TOKEN` | Optional | If set and still valid, OPS password login can be skipped. |
| `PATSIGHT_API_KEY` | Optional | PatSight API key (`xak_...`). Replaces account/password entirely: no OPS login, no token refresh, and no credentials or token cache are written to disk. Job metadata and requested exports may still be stored locally. When set (and no explicit `--token` / `--account` / `--password` is passed), the other configured credentials are ignored. |
| **API hosts (PatSight client)** | | |
| `PATSIGHT_URL` | Optional | PatSight site origin; patent API base is `{PATSIGHT_URL}/patent/api`. Default: `https://patent.xinsight-ai.com` |
| `OPS_URL` | Optional | OPS origin; token and verify URLs are derived under `/api/...`. Default: `https://xops.xtalpi.com` |
| **Local storage (patsight-cli)** | | |
| `PATSIGHT_CLI_CLIENT_DB` | Optional | SQLite database for cached tokens and job metadata. Default: `%LOCALAPPDATA%\patsight-cli\tasks.db` on Windows, `~/.local/share/patsight-cli/tasks.db` elsewhere. Legacy aliases: `XCLI_CLIENT_DB`, `PATSIGHT_CLIENT_DB`. |
| `PATSIGHT_CLI_WORKDIR` | Optional | Directory for downloaded exports (e.g. CSV). Default: `%LOCALAPPDATA%\patsight-cli\output` on Windows, `~/.local/share/patsight-cli/output` elsewhere. Legacy aliases: `XCLI_WORKDIR`, `PATSIGHT_WORKDIR`. |

**Not** required for `patsight-cli clients` (lists registered client types only).

Copy `.env.example` to `.env` and fill in values for your environment.

### Loading `.env` in different contexts

- **CLI (`patsight-cli ...`)**: loads `.env` automatically from the current directory tree (via `python-dotenv`).
- **Library (`import patsight_cli`)**: does **not** load `.env` automatically. Call `load_dotenv()` yourself if you use a `.env` file:

  ```python
  from dotenv import find_dotenv, load_dotenv
  load_dotenv(find_dotenv())
  ```

Optional YAML profiles are documented in `docs/examples/profile.yaml` (`--config` / `--profile` on the CLI).

---

## Command-line usage

### Global options

| Option | Description |
|--------|-------------|
| `--config PATH` | YAML file with named profiles (optional). |
| `--profile NAME` | Profile name inside `--config`. |
| `--verbose` | Enable debug logging. |

### Subcommands

| Command | Purpose |
|---------|---------|
| `clients` | List registered client type names. |
| `login` | Verify credentials and cache token (PatSight). |
| `submit` | Submit a job (PatSight: PDF path and `--job-type`). |
| `status` | Query job status by `--job-id`. |
| `result` | Fetch finished result, export file, and include statistics summary. |
| `export` | Export finished job file only (no statistics). |
| `report` | Generate HTML summary from live API or `--from-json`. |
| `image extract` | Recognize chemical structures in one image with the existing MolVision endpoint. |
| `structure search` | Search the current user's jobs by substructure and export one CSV row per matching molecule (all positions are in `pos_infos`). |
| `structure list` | List molecules and their stable IDs for selecting an edit target. |
| `structure edit` | Preview and update one ordinary structure from SMILES. |
| `structure edit-compound` | Preview and update the shared structure of a compound (bioactivity or ADMET view). |
| `structure edit-iupac` | Preview and update one IUPAC task structure/name record (actions 2/6/26); owner only. |
| `activity list` | Expand all biological or ADMET activities and filter them locally. |
| `activity edit` | Preview and update one existing bioactivity or ADMET assay. |
| `patent list` | Search the current user's patents by title/abstract keyword or task filters. |
| `patent detail` / `patent editors` | Get one patent and its editor history. |
| `patent export` | Export filtered patents as a local zip. |
| `shared-folder` | Manage shared folders, members and archived patents. |

PatSight-related flags include `--api-key`, `--account`, `--password`, `--token`, `--folder-id`, `--patsight-url`, `--ops-url`, and URL overrides; see `patsight-cli <command> --help`.

### Which backend does a command use?

- **`--client` selects the client type.** The default is **`patsight`**, so if you omit `--client`, every command uses the PatSight client (until you add more backends and change the default in code).
- To be explicit, pass **`--client patsight`** on each command.
- Run **`patsight-cli clients`** to print the registered client names (JSON). If you only see `patsight`, that is the only backend available.

This design is intentional: one default client keeps short commands simple, while `--client` and YAML profiles keep multi-backend setups explicit.

### Authentication and token persistence

- **There is no interactive “logged-in shell”.** Each `patsight-cli` run is a **new process**. Nothing is stored in your terminal session after the command exits.
- **Windows PowerShell**: set env vars with `$env:NAME = "value"` for the current session; use `[Environment]::SetEnvironmentVariable("NAME", "value", "User")` for persistence, or put them in `.env`. The prebuilt binary and pip-installed CLI read `.env`; the self-check scripts read environment variables only (not `.env`), so set the key in the shell too when running a self-check.
- **OPS tokens can expire** (policy is enforced by the server). The PatSight client **verifies** the token on each run; if it is invalid, it **refreshes** using account and password when those are available (environment, `.env`, or flags).
- **`patsight-cli login` is optional for daily use.** Commands such as `submit`, `status`, and `result` call **`login()` internally** anyway. Use `login` when you want to **check credentials** or **warm the token cache** without doing other work.
- **Where the token is remembered between runs:**
  - **`PATSIGHT_TOKEN`** in the environment or `.env` (CLI loads `.env` automatically).
  - **SQLite** at `PATSIGHT_CLI_CLIENT_DB` (default `%LOCALAPPDATA%\patsight-cli\tasks.db` on Windows, `~/.local/share/patsight-cli/tasks.db` elsewhere), keyed by client instance name (`--name`, default `default`).

So you **do not** need to run `login` before every other command: configure account/password once (or rely on a token in `.env`), then run `submit` / `status` / `result` as needed. If the token expires and password is still configured, the next command refreshes it automatically.

**API key instead of account/password.** Create a key in the PatSight user center, then export it. Every command works the same way: no OPS login is performed, and no credentials or token cache are written. The key is only sent on each request. Job metadata and requested exports may still be stored locally:

```bash
export PATSIGHT_API_KEY="xak_..."        # Linux/macOS
# PowerShell: $env:PATSIGHT_API_KEY = "xak_..."
patsight-cli status --job-id <id>
```

If PatSight rejects the key (revoked or expired), the CLI stops immediately and says so instead of retrying; there is nothing to refresh.

### CLI examples

```bash
# List registered client types (see what --client can be)
patsight-cli clients

# Optional: verify credentials and cache token for later runs
patsight-cli login --client patsight \
  --account "$PATSIGHT_OPS_ACCOUNT" \
  --password "$PATSIGHT_OPS_PASSWORD"

# Same as --client patsight; omitted here because patsight is the default
patsight-cli submit --pdf-path /path/to/patent.pdf --job-type structureAndActivity

# Limit extraction to specific pages (maps to API pdf_slice)
patsight-cli submit --pdf-path /path/to/patent.pdf --job-type structureAndActivity --pages "1-5,7,9-12"

# Composite job: semicolon separates page ranges per action
patsight-cli submit --pdf-path /path/to/patent.pdf --job-type structureAndActivityReaction --pages "1-5,7;9-12,15"

# Explicit client (equivalent when only patsight exists)
patsight-cli status --client patsight --job-id "<job_id>"

# Default export: bioactivity CSV for structure/activity jobs
patsight-cli result --job-id "<job_id>"

# ADMET data as Excel
patsight-cli result --job-id "<job_id>" --job-type structureAndActivity --export-type admet --format xlsx

# Reaction job: synthesis routes as JSON
patsight-cli export --job-id "<job_id>" --job-type reaction --format json

# IUPAC job: chemical structures as SDF
patsight-cli export --job-id "<job_id>" --job-type iupac --format sdf

patsight-cli report --job-id "<job_id>" -o report.html
patsight-cli report --from-json saved_result.json -o report.html

# Keyword search: title/abstract content search only, not target search
patsight-cli patent list --name "GLP-1" --name-field title --fetch-all

# Recognize a standalone structure image (synchronous, no job or polling)
patsight-cli image extract --image-path ./structure.png

# Substructure search: one CSV row per matching molecule, with source provenance in pos_infos
patsight-cli structure search --smiles "c1ccccc1" -o structure_hits.csv

# Fetch all biological activities and filter locally
patsight-cli activity list --task-id 123 --parameter IC50 --unit nM \
  --value-op lt --value 100 -o activities.csv
```

These commands reuse existing PatSight endpoints. This release supports title/abstract keyword search, substructure search only, and CLI-local activity filtering; it does not add exact/similar structure search, full target search, or new backend endpoints.

### Editing existing data

Structure and activity edits are two-step operations. Read a target first, see a preview, confirm, then write and read the record back:

```bash
# Stable mol_id / property_id values for edit targets
patsight-cli structure list --task-id 123 -o structures.csv

# Preview only when stdin is not interactive (exit code 2, no write)
patsight-cli structure edit --task-id 123 --mol-id 456 --smiles "CCO"

# After the user approves the preview, skip the prompt for that exact command
patsight-cli structure edit --task-id 123 --mol-id 456 --smiles "CCO" --yes

# Shared compound structure: the preview warns that bioactivity and ADMET views change together
patsight-cli structure edit-compound --task-id 123 --mol-id 456 --property-id 789 \
  --data-type bio --smiles "CCO"

# IUPAC tasks (action 2/6/26): owner only; structure-only writes regenerate the name on the server
patsight-cli structure edit-iupac --task-id 123 --mol-id 456 --iupac-name "ethanol"

# Existing assay record: only the supplied fields change
patsight-cli activity edit --task-id 123 --mol-id 456 --property-id 789 \
  --assay-id 101 --data-type bio --value "12"
```

`structure list` provides `mol_id` and `property_id`; `activity list` provides `property_id` and `assay_id`. Use an activity row's `property_id` to find its `mol_id` in `structure list`. An ADMET row needs `--data-type admet`, and IUPAC commands require the task owner. With a terminal, omitting `--yes` asks for confirmation. `--interactive` asks on stdin even when stdin is not a terminal. Without either flag on non-interactive stdin, the command prints the preview and exits 2 without writing.

Writes are never retried automatically. The result has one of these `status` values:

| Status | Meaning | Next step |
|---|---|---|
| `written` | The write succeeded and readback matched. | Done. |
| `confirm_required` | Preview only; no write happened. | Show the preview to the user, then rerun with `--yes` after approval. |
| `cancelled` | The user declined the prompt. | No write; ask before trying again. |
| `write_failed` | The server rejected the write (for example 4xx or authentication). | Report the error; do not retry unchanged. |
| `result_unknown` | Timeout, 5xx, 429, or a non-JSON write response; the write may have applied. | Read the target again. Do not retry the write until the current value is known. |
| `readback_failed` | The write response succeeded but reading the value back failed. | Read the target again; do not retry the write blindly. |
| `readback_mismatch` | Readback differs from the requested value, usually because another edit raced. | Show both values and re-read before deciding. |

Successful writes print JSON to stdout. Other edit outcomes print JSON to stderr and exit 2.

---

## Python library usage

### Install

The standalone executable does not include the Python API. Install the Python package as above (`pip install ...`), then import `patsight_cli`.

### Basic example (PatSight)

```python
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())  # optional: mirrors CLI .env behaviour

from patsight_cli import PatSightClient

client = PatSightClient()
# Or pass credentials explicitly:
# client = PatSightClient(account="...", password="...")

info = client.submit_job(
    {"pdf_path": "/path/to/patent.pdf", "job_type": "structureAndActivity"}
)

# Optional page ranges (``pages`` or ``pdf_slice``; empty means all pages)
info = client.submit_job(
    {
        "pdf_path": "/path/to/patent.pdf",
        "job_type": "structureAndActivity",
        "pages": "1-5,7,9-12",
    }
)
status = client.query_status(info["job_id"])
result = client.fetch_result(
    info["job_id"],
    export_type="bioactivity",
    file_format="csv",
)
print(result.output_path)
```

`import patsight_cli` registers built-in clients (including `patsight`). If you only import submodules, ensure `import patsight_cli.clients` (or `import patsight_cli`) runs before `ClientRegistry.create("patsight", ...)`.

### Register a custom client

```python
from patsight_cli.base import RemoteJobClient
from patsight_cli.registry import ClientRegistry
from patsight_cli.models import JobResult, JobStatus

@ClientRegistry.register("acme")
class AcmeClient(RemoteJobClient):
    def login(self) -> None: ...
    def submit_job(self, payload): ...
    def query_status(self, job_id: str, job_type: str = "") -> JobStatus: ...
    def fetch_result(self, job_id: str, **kwargs) -> JobResult: ...
```

Import your module before calling `ClientRegistry.create("acme", ...)`.

---

## License

MIT License. Copyright (c) 2026 Xtalpi — see [`LICENSE`](LICENSE) for the full text.
