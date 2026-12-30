---
name: patsight
description: 用 patsight-cli 把专利 PDF 提交到 PatSight 做结构、活性、反应、IUPAC 抽取，然后查询进度、取结果、导出表格；也用于识别化学结构图、按标题/摘要搜已有专利、做子结构检索、多活性筛选，以及编辑已有的结构、IUPAC 名称和生物/ADMET 活性数据。当用户提到 PatSight、专利抽取、专利检索、结构识别、结构检索、编辑结构或活性数据，或从专利 PDF 里批量提取化合物/活性数据时使用。只通过 patsight-cli 调用，不要自己拼 HTTP 请求。
metadata:
  patsight-cli: ">=0.3,<0.4"
---

# PatSight

PatSight 把专利 PDF 里的化合物结构、生物活性、反应式和 IUPAC 名抽成结构化表格。抽取在服务端异步执行：**提交拿到 job_id 之后必须轮询**，不会立刻有结果。

## 前置条件

1. `patsight-cli` 已安装，版本满足 `metadata.patsight-cli` 的要求。没有的话，优先用与系统匹配的 release 包（Windows x64、macOS arm64/x64、Linux x64）：解压后把可执行文件所在目录加入 PATH，不需要 Python。需要 Python 库或本地开发时，再执行：

   ```bash
   pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"
   ```

2. 环境里有 `PATSIGHT_API_KEY`（形如 `xak_…`）。Key 由用户在 PatSight 网页的用户中心创建。CLI 会自动读 `.env`，但自检脚本只读当前 shell 的环境变量。

先跑一次自检。脚本和这份 SKILL.md 在同一个目录下的 `scripts/` 里，用绝对路径调——你的工作目录是用户的项目目录，`scripts/preflight.sh` 会找不到文件。Linux/macOS 或 Git Bash 用 `preflight.sh`：

```bash
bash "<本文件所在目录>/scripts/preflight.sh"
```

Windows 原生 PowerShell 用 `preflight.ps1`：

```powershell
powershell -ExecutionPolicy Bypass -File "<本文件所在目录>\scripts\preflight.ps1"
```

自检只查本地环境，不联网。Key 是否真的有效，第一次真实调用才知道。

## 四条主流程

这四条覆盖一次新的 PDF 抽取。已经提交过的专利怎么搜、结构图怎么识别、子结构怎么查、活性怎么筛，放在后面的「第一阶段的其他能力」；编辑已有数据见「编辑已有数据」。

### 1. 提交

```bash
patsight-cli submit --pdf-path ./US1234567B2.pdf --job-type structureAndActivity
```

输出 JSON，取其中的 `job_id`。批量提交就是对多个文件循环调用——每个文件一次，不要拼成一个请求。

`--job-type` 决定抽取什么：

| job-type | 抽取内容 | 后端 action |
|---|---|---|
| `structureAndActivity` | 结构 + 生物活性（最常用） | `0` |
| `structure` | 只要结构 | `2` |
| `iupac` | 只要 IUPAC 名称 | `6` |
| `iupacAndStructure` | IUPAC + 结构 | `26` |
| `reaction` | 反应式 | `1` |
| `structureAndActivityReaction` | 结构 + 活性 + 反应 | `0,1` |

`structure`（action 2）是纯结构任务，但和 6/26 一样位于 IUPAC 环境；编辑已有结构时普通 `structure edit` 会被拒绝，必须使用 `structure edit-iupac`。

只抽部分页面用 `--pages`，例如 `--pages '1-5,7'`；复合类型用分号分段：`--pages '1-5;9-12'`。省略就是全文。

### 2. 查进度

```bash
patsight-cli status --job-id <job_id>
```

输出里的 `status` 字段：

- 完成：`done` / `completed` / `success` / `finished`。
- 失败：`failed` / `error` / `cancelled` / `canceled` / `timeout`。
- 进行中：**上面两组之外的任何状态**，包括 `unknown`（服务端还没给状态）和以后新增的状态。**继续等**，不要当作失败，也不要重新提交。

失败时先看 `detail` 字段，那里是服务端给的原因。

轮询间隔 30–60 秒。专利文档通常几分钟，页数多的会更久。

### 3. 取结果

```bash
patsight-cli result --job-id <job_id>
```

下载导出文件到 `--workdir`（默认 Linux/macOS 为 `~/.local/share/patsight-cli/output`，Windows 为 `%LOCALAPPDATA%\patsight-cli\output`），并把 JSON 摘要打到 stdout。摘要有统计信息和文件路径。

`result` 也不等任务：没完成会报 `Job not finished`。所以先 `status` 确认完成，再取结果。

### 4. 只导出文件

```bash
patsight-cli export --job-id <job_id>
```

`export` 和 `result` 一样不等任务，只是不打统计摘要。没完成时都报 `Job not finished`。

需要一份能直接给人看的 HTML 摘要时跑 `report`：

```bash
patsight-cli report --job-id <job_id> -o patsight_report.html
```

`result` / `export` 的 `--format` 默认值随任务类型变（结构类和 IUPAC 默认 csv，反应默认 xlsx），支持的格式也受任务类型限制。需要特定格式时显式传 `--format xlsx`。

## 第一阶段的其他能力

本版 CLI 不新增 PatSight 后端接口。下面的能力都复用现有接口；结构检索只做子结构，不做精确或相似匹配，也不做完整靶点检索。

### 5. 按关键词搜已有任务

```bash
patsight-cli patent list --name "GLP-1" --name-field title --fetch-all
```

`--name` 是关键词；`--name-field` 写 `title`、`abstract` 时查标题和摘要，也可以写 `file_name`、`remarks`，但这两个不是内容检索。只查当前用户自己的任务；查某个共享文件夹时加 `--folder-id <id>`，一次一个文件夹。输出 JSON 里的 `data.task_info` 是任务清单。

本版没有靶点、别名或多靶点检索；搜不到时不要默认是关键词写错，先看你要找的内容是否只存在于靶点字段里（本版不检索这些字段）。

### 6. 识别化学结构图

```bash
patsight-cli image extract --image-path ./structure.png
```

同步上传并返回识别结果，不需要提交任务或轮询。默认 `label=molvision`；输出 JSON 的 `data` 是结构列表，字段包括 `smiles` 和 `sdf_str`。图片格式按现有网页接口支持的来（网页端当前接受 png/jpg/jpeg/webp/bmp），文件必须带扩展名。

### 7. 用子结构检索专利

```bash
patsight-cli structure search --smiles "c1ccccc1" -o hits.csv
```

先用 `searched_smiles` 找候选任务，再逐个任务的 `/structures?sub_structure=...` 取匹配结构。结果写成 CSV，每个匹配分子一行（同一分子的全部原文位置放在 `pos_infos`），带 `task_id`、`file_name`、`smiles`、`sdf_str`、页码、坐标和 `pos_infos` 等来源信息；stdout 的 `output_path` 是实际路径。不传 `-o` 时写到 `--workdir` 下，名字是 `patsight_structure_search_<时间>.csv`。没有匹配也会写一份只有表头的 CSV，`match_count` 是 0。

查共享文件夹加 `--folder-id <id>`。只能做子结构；没有精确、相似结构检索的开关，不要拿其他参数模拟。

### 8. 查看并筛选多活性

```bash
patsight-cli activity list --task-id 123 --model EGFR --parameter IC50 --unit nM --value-op lt --value 100 -o activities.csv
```

一次取回该任务的全部生物活性（`--data-type admet` 取 ADMET），在 CLI 本地展开成一行一个实验。`--model`、`--parameter`、`--unit` 都是不区分大小写的包含匹配；`--value-op` 为 `lt/le/gt/ge` 时要求 `--value` 是数字，并与 `qualitative_value` 比较。原值、`qualitative_value_signal`、单位和来源都保留在结果里。加 `-o` 才写 CSV；不加就只输出 JSON。

### 9. 任务来源、导出与共享文件夹

```bash
patsight-cli patent detail --task-id 123
patsight-cli patent editors --task-id 123
patsight-cli patent export --zip --fetch-all -o patents.zip
patsight-cli shared-folder patents add --folder-id 456 --task-id 123
patsight-cli patent remark set --task-id 123 --remark "reviewed"
```

`patent list` 和 `patent export` 在本地有筛选条件时要用 `--fetch-all` 拉全量，避免只处理第一页。共享文件夹归档和备注是写操作，先确认当前 Key 有对应接口权限；返回 403 时按权限问题处理，不要重试。文件夹成员和文件夹本身的增删改不在这个 skill 范围内。

## 编辑已有数据

结构、IUPAC 和活性编辑是写操作，顺序固定：读目标、预览、用户确认、写前再读、写入、回读。不要把预览和写入合成一步，也不要在用户没批准时先加 `--yes`。

### 找到要改的记录

```bash
patsight-cli structure list --task-id 123
patsight-cli activity list --task-id 123 --data-type bio
```

`structure list` 的每行给出 `mol_id`、`property_id` 和 `iupac_name`。`activity list` 的每行给出 `property_id` 和 `assay_id`；用这一行的 `property_id` 回 `structure list` 找对应的 `mol_id`。ADMET 记录用 `--data-type admet`，不要拿 bio 视图里的记录猜。

### 先只看预览

```bash
patsight-cli structure edit --task-id 123 --mol-id 456 --smiles "CCO"
patsight-cli structure edit-compound --task-id 123 --mol-id 456 --property-id 789 --data-type bio --smiles "CCO"
patsight-cli structure edit-iupac --task-id 123 --mol-id 456 --iupac-name "ethanol"
patsight-cli activity edit --task-id 123 --mol-id 456 --property-id 789 --assay-id 101 --data-type bio --value "12"
```

非交互运行时（包括 agent 调用），不带 `--yes` 的命令只输出预览，`status` 是 `confirm_required`，退出码 2，不写入。终端里会问 `y/N`；要从 stdin 显式确认可加 `--interactive`。**不要第一次调用就加 `--yes`。**

把预览里的 `changed_fields` 给用户看；`structure edit-compound` 还要说明共享结构会同时影响生物活性和 ADMET 视图。用户明确同意后，用同一组目标重跑并加 `--yes`。写入前 CLI 会再读一次目标，和这次命令的预览比较；跨进程重跑不会保存上一次预览，目标发生变化时必须重新预览再确认，不要硬写。

各命令的分工：

- `structure edit`：非 IUPAC 任务（动作不含 2、6 或 26）的页面结构，按任务或共享访问权限判断。IUPAC 环境任务（动作含 2、6 或 26）会被拒绝，必须走 `structure edit-iupac`；action 2 虽是纯结构任务，也在这个环境里。
- `structure edit-compound`：化合物共享结构；`--data-type bio|admet` 只是选择视图，预览的 `impact` 会提示两边的视图一起变。
- `structure edit-iupac`：IUPAC 名称和结构，只有任务所有者能写。只给 `--iupac-name` 时用现有的名称转 SMILES 接口校验并生成结构；只给 `--smiles` 时服务端会重新生成名称，预览会提示旧名称不再保留。
- `activity edit`：只改现有活性记录的 `bioassay_model`、`measurement_parameter`、`unit`、`qualitative_value` 中被传的参数，其余三个字段保持原值。`--data-type` 必须和记录实际类型一致。

本版只编辑已有记录，不新增或删除结构、IUPAC、活性数据；接口不覆盖的字段也不改。写入后用返回的 `status` 判断结果：

| `status` | 含义 | 该怎么做 |
|---|---|---|
| `written` | 写入成功，回读与请求一致 | 完成，把结果给用户 |
| `confirm_required` | 只出了预览，没有写入 | 给用户看预览，同意后加 `--yes` |
| `cancelled` | 用户在提示里取消 | 没有写入，先问用户 |
| `write_failed` | 服务端拒绝写入（4xx、鉴权失败等） | 报错；不要原样重试 |
| `result_unknown` | 超时、5xx、429 或非 JSON 写响应，写入可能已经生效 | **不要重试写入**；先用 `structure list` / `activity list` 重读当前值 |
| `readback_failed` / `readback_mismatch` | 写响应成功但回读失败或与请求不一致 | 先重读并告诉用户；不要盲目重试写入 |

编辑写请求不会自动重试。用户没同意、目标在预览后变化、或结果不确定时，都不要自己重跑 `--yes`。

## 失败怎么判断

只看一件事：**是凭据问题还是服务问题**。按下面表里的关键子串去匹配，不要拿整句去对——报错文本会变，子串不会。

| 现象 | 含义 | 该怎么做 |
|---|---|---|
| 报错里带 `HTTP 401` | Key 失效、被吊销 | 停下来告诉用户去用户中心重建 Key，并重设 `PATSIGHT_API_KEY`。**不要重试**，重试只会同样失败 |
| 报错里带 `HTTP 403` | Key 本身可能有效，但没有该接口或该资源的权限 | 按权限问题处理：把 `folder_id` / `task_id` 和操作报给用户，**不要重试**，不要绕过接口，也不要直接让用户重建 Key |
| 查询或导出请求带 `HTTP 503` / `500` / `502` / `504` / `429`，或超时 | PatSight 或校验服务暂时不可用 | 查询/导出的读取请求由 CLI 自动退避重试到上限（默认 5 次）；仍失败就报障。编辑写请求不重试，按编辑结果的 `status` 处理 |
| 编辑结果 `status` 是 `result_unknown` / `readback_failed` / `readback_mismatch` | 写入可能已生效，或写入成功但回读有问题 | 不要重试写入；先重读当前值，把差异交给用户判断 |
| 报错里有 `Job not finished` | 任务还在跑 | 回到 `status` 轮询 |

CLI 内部的退避重试结束后，不要再手工重试；若外层还要重试其他命令，连续失败 3 次就把错误原样报给用户。

## 边界

- 一次只处理一个 PDF。需要批量就循环，把每个 `job_id` 记下来。
- 不要自己去猜下载地址或拼 API 路径——`result` / `export` 已经把文件取到本地了。
- 不要为了"保险"重复提交同一个文件：重复提交会重复消耗组织额度。
- 完整参数表见 `references/commands.md`；卡住了看 `references/troubleshooting.md`。
- 本版支持标题/摘要关键词、子结构检索、CLI 本地活性筛选，以及通过现有接口编辑已有结构和活性数据。不要承诺精确或相似结构检索、靶点检索、新增/删除结构或活性记录、接口不覆盖的字段编辑，也不要自己拼 HTTP 请求绕过 CLI。
