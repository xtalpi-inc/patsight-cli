# Self-check for the patsight skill (Windows PowerShell 5.1+): local environment only.
# No network, no request, and the key is never printed.
# Exit code 0 means you can start using the skill; non-zero means something must be fixed first.

$ErrorActionPreference = 'Stop'

function Fail([string]$Message) {
    [Console]::Error.WriteLine("FAIL: $Message")
    exit 1
}

function Ok([string]$Message) {
    Write-Output "ok: $Message"
}

function Warn([string]$Message) {
    [Console]::Error.WriteLine("warn: $Message")
}

function ConvertTo-Version([string]$Value) {
    $parts = @($Value.Trim().Split('.'))
    while ($parts.Count -lt 3) {
        $parts += '0'
    }
    return [version]::Parse(($parts[0..2] -join '.'))
}

function Test-Below([string]$Left, [string]$Right) {
    return (ConvertTo-Version $Left) -lt (ConvertTo-Version $Right)
}

# 1) Is the CLI there, and does it run
$cli = Get-Command 'patsight-cli' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $cli) {
    $cli = Get-Command 'patsight-cli.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
}
if (-not $cli) {
    Fail "patsight-cli is not on PATH. With Python: pip install `"git+https://github.com/xtalpi-inc/patsight-cli.git`"; on Windows without Python, download the release zip and add its folder to PATH"
}

$cliPath = $cli.Path
if (-not $cliPath) {
    $cliPath = $cli.Definition
}

try {
    & $cliPath clients *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "clients command failed"
    }
} catch {
    Fail "patsight-cli exists but cannot run; reinstall and retry"
}

Ok "patsight-cli runs"

# 2) Is the version right. The constraint is written in one place only, the frontmatter of
#    SKILL.md; parse its literal meaning here instead of copying a version into the script.
$skillMd = Join-Path $PSScriptRoot '..\SKILL.md'
$constraint = ''
$constraintLine = Select-String -Path $skillMd -Pattern 'patsight-cli:\s*"([^"]+)"' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($constraintLine) {
    $constraint = $constraintLine.Matches[0].Groups[1].Value
}

$lowerMatch = [regex]::Match($constraint, '>=\s*([0-9]+(?:\.[0-9]+)*)')
$upperMatch = [regex]::Match($constraint, '<\s*([0-9]+(?:\.[0-9]+)*)')
$lower = if ($lowerMatch.Success) { $lowerMatch.Groups[1].Value } else { '' }
$upper = if ($upperMatch.Success) { $upperMatch.Groups[1].Value } else { '' }

# Ask the CLI itself first (--version): once frozen into a single executable there is neither a
# shebang nor an interpreter to ask. Then fall back to python; failing to get a version is only
# a warning, not something that should block the user.
$version = 'unknown'
try {
    $versionOutput = & $cliPath --version 2>$null
    if ($LASTEXITCODE -eq 0 -and $versionOutput) {
        $firstLine = @($versionOutput)[0].ToString().Trim()
        if ($firstLine) {
            $version = ($firstLine -split '\s+')[-1]
        }
    }
} catch {
    $version = 'unknown'
}

if ($version -eq 'unknown') {
    foreach ($candidate in @('python', 'py')) {
        $python = Get-Command $candidate -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $python) {
            continue
        }
        try {
            $found = & $python.Path -c 'import patsight_cli; print(patsight_cli.__version__)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $found) {
                $version = (@($found)[0]).ToString().Trim()
                break
            }
        } catch {
            continue
        }
    }
}

if (-not $constraint) {
    Warn "cannot read the version constraint from $skillMd, skipping the version check"
} elseif ($version -eq 'unknown') {
    Warn "cannot determine the version, so cannot confirm it satisfies $constraint; if argument errors show up later, upgrade the CLI first"
} else {
    $bad = $false
    try {
        if ($lower -and (Test-Below $version $lower)) {
            $bad = $true
        }
        if ($upper -and -not (Test-Below $version $upper)) {
            $bad = $true
        }
    } catch {
        Warn "cannot compare version $version, skipping the version check"
    }
    if ($bad) {
        Fail "version $version does not satisfy $constraint, so the skill and the CLI may disagree on parameters. Upgrade: pip install -U `"git+https://github.com/xtalpi-inc/patsight-cli.git`", or use the exe from the latest release"
    } else {
        Ok "version $version (requires $constraint)"
    }
}

# 3) Is the key present and well formed. Read it from the environment only: a key in a command
#    line ends up in shell history and is visible to other processes, while this script's own
#    instructions say never to expose the key text.
$apiKey = $env:PATSIGHT_API_KEY
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    Fail "PATSIGHT_API_KEY is not set. Create a key in the user center of the PatSight web page, then set `$env:PATSIGHT_API_KEY = `"xak_...`" in PowerShell"
}

if (-not $apiKey.StartsWith('xak_')) {
    Fail "PATSIGHT_API_KEY does not start with xak_, so it looks like a token from another system. Replace it with a key issued by the PatSight user center"
}

Ok "key looks like xak_… (length $($apiKey.Length))"

Write-Output ""
Write-Output "Self-check passed. Whether the key really works only shows on the first real call."
