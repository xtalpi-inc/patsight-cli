# 出问题时先看这里

按现象查。每条都写清楚**是什么**、**接下来做什么**，不要靠试。

## Key 相关

### 报错里带 `HTTP 401`

Key 被吊销、过期，或者根本不是这把。

**做什么**：停下来，告诉用户去 PatSight 网页的用户中心重新创建 Key，然后重设 `PATSIGHT_API_KEY`。

**不要做的事**：不要重试。Key 不会自己恢复，重试只会得到同一个结果，还会盖掉真正的原因。也不要自己换回账号密码——那是用户的凭据决定。

### 报错里带 `HTTP 403`

Key 本身可能有效，但这个用户没有该接口或该资源（比如目标文件夹）的权限。

**做什么**：按权限问题处理，把请求的资源（folder id / job id）和操作报给用户；如果是写操作，先确认当前 Key 有对应接口权限。

**不要做的事**：不要重试，不要绕过接口，也不要直接让用户重建 Key。

### `FAIL: 没有设置 PATSIGHT_API_KEY`

环境里没有这个变量。

**做什么**：让用户创建 Key 并设置环境变量：Linux/macOS 用 `export PATSIGHT_API_KEY="xak_…"`，PowerShell 用 `$env:PATSIGHT_API_KEY = "xak_…"`。注意 `export` / `$env:` 只对当前 shell 有效，跨会话要写进 shell 配置 / 用户环境变量。自检脚本只读当前 shell 的环境变量，不读 `.env`；`.env` 只对 CLI 本身有效。

### `FAIL: PATSIGHT_API_KEY 不是 xak_ 开头`

填成了别的系统的 token（OPS token、GitHub token 之类）。

**做什么**：换成 PatSight 用户中心发的 Key。这个前缀是服务端用来区分走哪条鉴权路径的，装错前缀会被当成 JWT 去验，然后 401。

## 服务不可用

### `HTTP 503` / 可重试状态码 / 超时

PatSight 或它背后的校验服务暂时不可用。这和 Key 坏了是两件事：503 说明**判不了**，不是**判为无效**。

**做什么**：查询和导出的读取请求中，CLI 已对 429、500、502、503、504 和网络错误自动退避重试到上限（默认 5 次）；还不行就把原始错误报给用户，说明是服务侧问题、Key 没动过。编辑写请求不重试，按编辑结果的 `status` 处理。

**不要做的事**：不要因为 503 就让用户重建 Key。那会白折腾一遍，而且故障期间还会反复发生。

## 编辑已有数据

### 编辑返回 `status` 为 `confirm_required`

这是预览，不是失败，也没有写入。**做什么**：把 `changed_fields` 给用户看，确认后同一条命令加 `--yes` 重跑。**不要做的事**：不要在用户没批准时加 `--yes`；也不要把预览里的目标当成已修改。

### 编辑返回 `status` 为 `result_unknown`

写请求超时、遇到 429/5xx，或者写响应不是 JSON。**写入可能已经生效**。**做什么**：先用 `structure list` 或 `activity list` 重读当前值，把结果告诉用户。**不要做的事**：不要重试同一个写请求；不要因为没拿到响应就断定没写进去。

### 编辑返回 `status` 为 `readback_failed` 或 `readback_mismatch`

写响应说成功，但回读失败或回读值与请求不一致。**做什么**：先重读目标，确认当前值；若和请求不一致，通常是并发修改或服务端归一化，把两边值交给用户判断。**不要做的事**：不要盲目重试写入。

### 编辑返回 `status` 为 `write_failed`

服务端拒绝了写请求，常见原因是 4xx、鉴权或参数校验失败。**做什么**：按错误原文处理；鉴权失败看 `HTTP 401` / `HTTP 403` 两节。**不要做的事**：不要原样重试；先按错误修正目标、参数或权限。

### 普通结构命令提示改用 `structure edit-iupac`

目标任务的 `action` 含 2、6 或 26，是 IUPAC 环境任务（含纯结构任务）。普通结构路径不会更新 IUPAC 名称，所以 CLI 拒绝写入。**做什么**：改走 `structure edit-iupac`；这条路只有任务所有者能写。**不要做的事**：不要绕过普通结构路由硬写。

### `structure edit-iupac` 提示 IUPAC 任务/所有者相关失败

IUPAC 结构编辑只有任务所有者能写；共享用户只能读，不能通过普通结构路径绕过。**做什么**：把任务 id 和操作用户告诉所有者确认；如果是权限问题按 `HTTP 403` 处理。**不要做的事**：不要换成普通结构命令重试。

## 任务相关

### `Job not finished`

`result` 和 `export` 都不等任务，任务还在跑。

**做什么**：回到 `status` 轮询，等 `status` 落到 `done` / `completed` / `success` / `finished` 再取结果或导出。每次轮询间隔 30–60 秒。

### `status` 一直是 `submitted` 或 `unknown`

刚提交时正常（服务端还没开始处理）。页数多的大文件本来就慢。

**做什么**：继续等，间隔 30–60 秒。持续超过半小时还是 `submitted`，把 `job_id` 给用户去网页上看，不要重复提交。

### `status` 是 `failed` / `error` / `cancelled` / `canceled` / `timeout`

这五个都是失败终态（和 SKILL.md 里列的一致）。**做什么**：先看输出里的 `detail` 字段，那里是服务端给的原因。然后再决定要不要重提。

常见原因：PDF 是扫描件没有文字层、页范围超出文档实际页数、文件本身损坏。

### `Unknown job_type` / 导出格式报错

`--job-type` 拼错了，或者 `--format` 与任务类型不匹配。

**做什么**：`--job-type` 只取 SKILL.md 里那六个值之一。格式报错时按错误里列出的可选值重传；不确定就**不要传 `--format`**，让 CLI 用该类型的默认值。

### 导出的表是空的

任务完成但没抽到东西。

**做什么**：先确认 `--job-type` 和实际任务一致——用 `structure` 去导一个只有 IUPAC 的任务，自然会空。再确认 `--pages` 覆盖的页里真的有目标内容。

## 安装与命令行环境

### `patsight-cli` 不在 PATH 上，或只装了可执行文件

优先从 release 页面下载对应平台的包（Windows x64 的 zip，macOS arm64/x64 或 Linux x64 的 tar.gz），解压后把可执行文件所在目录加入 PATH。Windows 的产物是 `patsight-cli.exe`，macOS/Linux 是 `patsight-cli`。需要 Python 库或本地开发时，再用 `pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"`。

## Windows 与 PowerShell

### `bash` 不是可识别的命令

Windows 原生 PowerShell 没有 bash。用同一套自检的 `preflight.ps1`：

```powershell
powershell -ExecutionPolicy Bypass -File "<本文件所在目录>\..\scripts\preflight.ps1"
```

### `powershell ... preflight.ps1` 被脚本执行策略拦住

临时绕过当前进程的执行策略：`powershell -ExecutionPolicy Bypass -File "<绝对路径>\preflight.ps1"`。不要改机器全局策略；这只运行本地自检脚本。

## 命令本身报错

### `error: the following arguments are required: ...`

少传了必填参数。`status` / `result` / `export` 都要 `--job-id`，`submit` 要 `--pdf-path`。

### `patsight-cli: error: unrecognized arguments: --api-key`

CLI 版本太老，没有 Key 模式。

**做什么**：升级到最新版，再跑一次自检确认版本。自检的调用方式和版本要求在 `SKILL.md` 里，不要自己拼路径。

### 排查时想看完整错误

`--verbose` 是全局参数，放在子命令前面：`patsight-cli --verbose status --job-id <id>`。CLI 自己的日志不打印请求头（实测连接失败路径 0 命中 Key），但贴之前还是先 `grep xak_` 扫一眼——日志内容会随依赖升级变化，这个保证不在我们手里。

## 第一阶段的其他能力

### `image extract` 报文件不存在或 `has no extension`

图片路径写错，或者文件没有扩展名。**做什么**：改成实际存在的带扩展名图片，例如 `.png`。格式按现有网页接口（当前 png/jpg/jpeg/webp/bmp）。**不要做的事**：不要为了绕过检查去改请求或重试同一个错误路径。

### `image extract` 返回图片无法解析或识别不到结构

服务端没有从图片里识别出结构。**做什么**：换一张更清晰、白底、结构居中的图再试一次；如果仍失败，把 `image_path` 和服务端返回的 `message` 给用户。**不要做的事**：不要反复重试同一张图，也不要把它当成 Key 问题。

### `structure search` 没有匹配

任务检索或结构匹配返回 0 条。**做什么**：先确认 SMILES 是子结构写法、目标确实包含这个子结构；再确认范围（自己的任务或某个 `--folder-id`）。`match_count` 为 0 是正常结果，默认仍会写一份表头 CSV。**不要做的事**：本版没有精确或相似匹配，不要改用其他命令模拟；也不要用 `patent list --searched-smiles` 的结果当作结构匹配清单。

### `structure search` 报 `Invalid SMILES` 或子结构查询失败

关键词任务列表本身返回了业务错误，或某个任务的结构查询失败。**做什么**：任务列表失败时会直接退出，把错误原文给用户并检查 SMILES；单个任务失败会记在 `errors` 里，其他任务的结果仍会写出。**不要做的事**：不要忽略 `errors` 后对 0 条结果下结论。

### `activity list` 报 `--value must be numeric`

用了 `--value-op lt/le/gt/ge`，但 `--value` 不是数字。**做什么**：数值比较只接受数字，例如 `--value 100`；如果是 `> 100` 这类表达式，拆成 `--value-op gt --value 100`。原记录里的 `qualitative_value_signal` 会原样保留，不会替你解释。

### `patent list --name` 找不到靶点

本版的内容检索只搜 `title` 和 `abstract`；`file_name` / `remarks` 也接受，但不是内容检索。没有 `target` / 别名 / 多靶点检索。**做什么**：改搜标题或摘要里的词；如果用户要找的是靶点字段，说明本版不支持，不要编一个字段名传过去。

### 共享文件夹归档或备注返回 `HTTP 403`

这是写操作。Key 本身可能有效，但没有该接口的权限。**做什么**：确认当前 Key 有写权限，或让用户在用户中心重新确认；把 `folder_id` / `task_id` 和操作报给用户。**不要做的事**：不要重试，也不要用其他接口绕过。
