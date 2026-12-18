# patsight skill 自检（Windows PowerShell 5.1+）：只查本地环境，不联网、不发请求、不打印 Key 原文。
# 退出码 0 表示可以开始用；非 0 表示有必须先解决的问题。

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
    if ($parts.Count -gt 3) {
        throw "too many version components"
    }
    while ($parts.Count -lt 3) {
        $parts += '0'
    }
    return [version]::Parse(($parts -join '.'))
}

function Test-Below([string]$Left, [string]$Right) {
    return (ConvertTo-Version $Left) -lt (ConvertTo-Version $Right)
}

# 1) CLI 在不在，能不能跑
$cli = Get-Command 'patsight-cli' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $cli) {
    $cli = Get-Command 'patsight-cli.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
}
if (-not $cli) {
    Fail "patsight-cli 不在 PATH 上。优先从 https://github.com/xtalpi-inc/patsight-cli/releases 下载 Windows x64 的 release zip，并把解压目录加入 PATH；需要 Python 库或本地开发时再 pip install `"git+https://github.com/xtalpi-inc/patsight-cli.git`""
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
    Fail "patsight-cli 存在但无法运行，重装后重试"
}

Ok "patsight-cli 可运行"

# 2) 版本对不对。版本约束只在 SKILL.md 的 frontmatter 里写一份，这里按它的字面意思
#    解析上下界，不再抄一个版本号到脚本里，否则两处迟早对不上。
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

# 先问 CLI 自己（--version）：冻结成单个可执行文件后既没有 shebang 也没有解释器可问。
# 问不到再退回 python；都问不到只是 warn，不该拦着用户用。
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
    Warn "读不出 $skillMd 里的版本约束，跳过版本检查"
} elseif ($version -eq 'unknown') {
    Warn "取不到版本号，无法确认是否满足 $constraint；后续报参数错误时先升级 CLI"
} elseif (-not $lower -and -not $upper) {
    Warn "读不出 $constraint 的版本上下界，跳过版本检查"
} else {
    $bad = $false
    $compared = $true
    try {
        if ($lower -and (Test-Below $version $lower)) {
            $bad = $true
        }
        if ($upper -and -not (Test-Below $version $upper)) {
            $bad = $true
        }
    } catch {
        $compared = $false
        Warn "版本号 $version 无法比较，跳过版本检查"
    }
    if (-not $compared) {
        # 已经 warn 过，这里不再输出 Ok，避免"跳过检查"和"检查通过"同时出现
    } elseif ($bad) {
        Fail "版本 $version 不满足 $constraint，skills 与 CLI 的参数可能对不上。升级：优先换用最新 release 里的 exe；需要 Python 库时再 pip install -U `"git+https://github.com/xtalpi-inc/patsight-cli.git`""
    } else {
        Ok "版本 $version（要求 $constraint）"
    }
}

# 3) Key 在不在、形状对不对。只从环境变量读：Key 出现在命令行参数里就会进 shell 历史，
#    也会被同机的进程看到，而这个脚本的说明书里写着不要把 Key 原文露出来。
$apiKey = $env:PATSIGHT_API_KEY
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    Fail "没有设置 PATSIGHT_API_KEY。去 PatSight 网页的用户中心创建 Key，然后 PowerShell 里设置 `$env:PATSIGHT_API_KEY = `"xak_...`""
}

if (-not $apiKey.StartsWith('xak_')) {
    Fail "PATSIGHT_API_KEY 不是 xak_ 开头，像是别的系统的 token。换成 PatSight 用户中心发的 Key"
}

Ok "Key 形如 xak_…（长度 $($apiKey.Length)）"

Write-Output ""
Write-Output "自检通过。Key 是否真的有效要等第一次真实调用才知道。"
