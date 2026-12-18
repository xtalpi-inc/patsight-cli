# patsight-cli 参数速查

覆盖四条主流程（submit / status / result / export）、report、关键词检索、MolVision、子结构检索、多活性、专利来源/导出，以及共享文件夹归档和备注。文件夹和成员管理类命令不在这里。除全局参数要放在子命令前之外，下面这组参数由文中各命令接受，后面不再重复列出；个别命令对 `--folder-id` 有必填或查询范围差异，见对应小节。

## 通用参数

| 参数 | 说明 |
|---|---|
| `--api-key` | PatSight API Key。等价于环境变量 `PATSIGHT_API_KEY` |
| `--account` / `--password` | 老的账号密码登录方式。用 Key 时不需要 |
| `--token` | 已有的 OPS token。用 Key 时不需要 |
| `--workdir` | 下载目录；默认 Linux/macOS 为 `~/.local/share/patsight-cli/output`，Windows 为 `%LOCALAPPDATA%\patsight-cli\output` |
| `--folder-id` | PatSight 文件夹 id；多数命令默认 0，共享文件夹管理命令必填，`patent list` / `structure search` 不传时查个人任务 |
| `--verbose` | 全局调试日志，必须放在子命令前 |
| `--config` / `--profile` | YAML 配置和其中的 profile 名，必须放在子命令前 |

Key 模式下 CLI 不登录、不刷新，也不保存凭据或 token；只把 Key 带在请求头上，任务元数据与显式导出文件仍可能写入本地。三套凭据不要混着配：显式传入的 `--token` / `--account` / `--password` 优先于环境变量 `PATSIGHT_API_KEY`，其余情况下设了环境 Key 就忽略其他配置凭据。

CLI 会自动读当前工作目录或其上级目录里的 `.env`（不向子目录查找）；自检脚本只读当前 shell 的环境变量。`--api-key` 和 `PATSIGHT_API_KEY` 给 CLI 用的是同一把 Key。自检脚本只从 `PATSIGHT_API_KEY` 读，因为 Key 放在命令行上会进 shell 历史。只用 `--api-key` 的话，做自检时临时设置一次环境变量（Linux/macOS 用 `export`，PowerShell 用 `$env:PATSIGHT_API_KEY = "xak_…"`），或者跳过自检——自检只是方便排查，不是运行前提。

## submit

```bash
patsight-cli submit --pdf-path <pdf> [--job-type <type>] [--pages <range>] [--remark <text>]
```

| 参数 | 说明 |
|---|---|
| `--pdf-path` | 专利 PDF 路径，必填 |
| `--job-type` | 抽取类型，见下表。默认 `structureAndActivity` |
| `--pages` | 页范围。单类型 `'1-5,7'`；复合类型分号分段 `'1-5;9-12'`。省略即全文 |
| `--remark` | 备注，最长 139 字符，会存到任务上 |
| `--payload` / `--payload-file` | 直接给完整 JSON payload，绕过上面这些参数 |
| `--action` | 已废弃的原始 API action 字符串，只在排查旧任务时用 |

job-type 取值：

| 值 | 抽取内容 |
|---|---|
| `structureAndActivity` | 结构 + 生物活性 |
| `structure` | 只要结构 |
| `iupac` | 只要 IUPAC 名称 |
| `iupacAndStructure` | IUPAC + 结构 |
| `reaction` | 反应式 |
| `structureAndActivityReaction` | 结构 + 活性 + 反应 |

输出 JSON 里主要字段：

| 字段 | 含义 |
|---|---|
| `job_id` | 后续 status / result / export 都用它 |
| `task_id` | 服务端任务 id |
| `doc_only_id` / `doc_id` | 从上传地址解析出的文档标识 |
| `job_type` / `api_action` | 实际用的类型和它的 API 编码 |
| `status` | 提交后的初始状态 |

## status

```bash
patsight-cli status --job-id <id> [--job-type <type>]
```

`--job-id` 必填。`--job-type` 可选，传了会走对应的视图查询。

输出字段：

| 字段 | 含义 |
|---|---|
| `job_id` | 任务 id |
| `status` | 小写状态。完成/失败的判定见 SKILL.md |
| `detail` | 失败原因或服务端消息，失败时先看这个 |
| `raw` | 服务端原始返回，排查时用 |

## result

```bash
patsight-cli result --job-id <id> [--job-type <type>] [--export-type <type>] [--format <fmt>]
```

下载导出文件到 `--workdir`，同时把 JSON 摘要打到 stdout。摘要里有统计信息和文件路径。

`--format` 默认值随任务类型变：结构类和 IUPAC 默认 `csv`，反应默认 `xlsx`。允许的格式也受任务类型限制，传错会报错并列出可选值。

`--export-type` 不传时按任务类型取默认：`structureAndActivity` / `structureAndActivityReaction` 默认 `bioactivity`，`structure` / `iupac` / `iupacAndStructure` 默认 `structures`，`reaction` 默认 `reactions`。可用值：`structureAndActivity` 是 `bioactivity`、`admet`、`namedStructures`；`structureAndActivityReaction` 再加 `reactions`；其余任务只有对应的一种。传错组合会报错并列出可用值。

## export

```bash
patsight-cli export --job-id <id> [--job-type <type>] [--export-type <type>] [--format <fmt>]
```

只导出文件，不打统计摘要。

**这个命令不会等你**：任务没完成会直接报 `Job not finished: job_id=…, status=…`。先 `status` 确认完成。

`--job-type` 推导失败时命令会明确要你显式传 `--job-type`。

## report

```bash
patsight-cli report --job-id <id> [-o <html path>]
patsight-cli report --from-json <saved result json> [-o <html path>]
```

生成一份自包含的 HTML 摘要，默认写到 `patsight_report.html`。两种来源选一种：在线拉取，或者从之前 `result` 存下来的 JSON 离线生成。


## patent list

```bash
patsight-cli patent list [--name <关键词>] [--name-field <字段>] [--fetch-all]
```

| 参数 | 说明 |
|---|---|
| `--name` | 关键词 |
| `--name-field` | 关键词字段：`file_name` / `remarks` / `title` / `abstract`。内容检索只支持 `title`、`abstract` |
| `--fetch-all` | 拉完所有分页；本地筛选和需要完整清单时用 |
| `--folder-id` | 只查指定的一个共享文件夹；不传查当前用户自己的任务 |
| `--view` | 环境视图：0 主视图，1 IUPAC |
| `--status` | 任务状态 |
| `--page` / `--per-page` | 单页查询用；`--fetch-all` 时从 `--page` 开始拉 |
| `--sort-by` / `--sort-dir` | 排序字段和方向（`asc` / `desc`） |
| `--searched-smiles` | 按任务的 `searched_smiles` 筛任务；不是子结构匹配结果 |
| `--remark` / `--creator-email` / `--unfiled` / `--multi-folder` / `--last-operator` / `--last-operated-after` / `--last-operated-before` | 本地筛选；和 `--fetch-all` 一起用 |

输出 JSON 的 `data.task_info` 是任务清单，`data.count` 是数量；`--fetch-all` 时，`data.fetched_all` 是 true。本版不支持靶点、别名或多靶点检索。

## patent detail / editors

```bash
patsight-cli patent detail --task-id <id>
patsight-cli patent editors --task-id <id>
```

`detail` 返回任务详情；`editors` 返回改过这篇专利的用户和最后操作时间。

## patent export

```bash
patsight-cli patent export --zip --fetch-all -o patents.zip
```

按 `patent list` 的筛选参数选任务，打包成 zip。`--zip` 必须传；`--no-editors` 可以跳过 editors 接口。`--export-type` / `--format` 的含义和 `result` 一致。

## patent remark set

```bash
patsight-cli patent remark set --task-id <id> --remark "<text>"
```

设置用户备注，最长 139 字。`--remark` 为空或省略会清除备注。这是写操作，需要当前 Key 具有对应接口权限。

## shared-folder patents

```bash
patsight-cli shared-folder patents add --folder-id <id> --task-id <id> [<id> ...]
patsight-cli shared-folder patents remove --folder-id <id> --task-id <id> [<id> ...]
```

把专利加入或移出共享文件夹。`--folder-id` 和至少一个 `--task-id` 必填。这是写操作；成员和文件夹本身的增删改不在这个 skill 的范围内。

## image extract

```bash
patsight-cli image extract --image-path <file> [--label molvision|patsight|iupac]
```

| 参数 | 说明 |
|---|---|
| `--image-path` | 化学结构图片路径，必填；文件必须存在并带扩展名 |
| `--label` | 现有后端的归属标签，默认 `molvision` |

同步上传，不产生任务，也不需要轮询。输出保留后端 JSON 响应；`data` 是结构列表，每项主要看 `smiles`、`sdf_str`。支持的图片格式按现有网页接口（当前 png/jpg/jpeg/webp/bmp）。CLI 会把上传文件名归一化成 `image.<扩展名>`，避免后端把带多个点的文件名判成非法。

## structure search

```bash
patsight-cli structure search --smiles <SMILES> [-o hits.csv]
```

| 参数 | 说明 |
|---|---|
| `--smiles` | 子结构 SMILES，必填 |
| `--folder-id` | 限定一个共享文件夹；不传查当前用户自己的任务 |
| `--view` | 环境视图：0 主视图，1 IUPAC |
| `-o` / `--output` | CSV 路径；默认写到 `--workdir` 下 `patsight_structure_search_<时间>.csv` |

先按 `searched_smiles` 找任务，再调用每个任务的 `/structures?sub_structure=<SMILES>`。只做子结构，不做精确或相似匹配。

stdout 输出：

| 字段 | 含义 |
|---|---|
| `smiles` | 查询用 SMILES |
| `task_count` | 查到并逐个查询的候选任务数 |
| `match_count` | 匹配分子行数 |
| `output_path` | 实际写出的 CSV |
| `errors` | 单个任务失败时的 `{task_id, error}` 列表；密钥鉴权失败不会在这里被吞掉 |

CSV 每个匹配分子一行，同一分子的全部原文位置放在 `pos_infos` 列。字段包括：`match_type`、`smiles`、`sdf_str`、`inchi`、`task_id`、`file_name`、`title`、`task_status`、`structure_record_id`、`property_id`、`structure_key`、`compound_number`、`page_idx`、`mol_idx`、`relative_rect`、`pos_infos`、`quality`、`duplicate_number`、`duplicate_count`。没有匹配也会写只有表头的 CSV。

## activity list

```bash
patsight-cli activity list --task-id <id> [筛选参数] [-o activities.csv]
```

| 参数 | 说明 |
|---|---|
| `--task-id` | 任务 id，必填 |
| `--data-type` | `bio`（默认）或 `admet` |
| `--model` | 实验模型，包含匹配，不区分大小写 |
| `--parameter` | 测量参数，包含匹配 |
| `--unit` | 单位，包含匹配 |
| `--value-op` | `contains`（默认）/ `eq` / `ne` / `lt` / `le` / `gt` / `ge` |
| `--value` | 要比较的值；`lt/le/gt/ge` 时必须为数字，并与 `qualitative_value` 比较 |
| `-o` / `--output` | 可选 CSV 路径；不传只输出 JSON |

从 `/task/<id>/compounds` 取回全部化合物和活性，在 CLI 本地展开成一行一个实验，再做筛选。原值、`qualitative_value_signal`、单位、实验条件、来源和结构都保留。

stdout 的 `rows` 是筛选后的记录，`count` 是行数，`source_error` 只在取任务详情失败时出现（活性行仍保留，来源字段为空）。CSV 字段是：`task_id`、`file_name`、`title`、`compound_number`、`compound_id`、`smiles`、`assay_id`、`bioassay_location`、`bioassay_model`、`measurement_parameter`、`unit`、`qualitative_value`、`qualitative_value_signal`、`data_type`。
