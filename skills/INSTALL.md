# 把 patsight skill 装到你的 agent

这份文件是给 agent 读的。用户会说"按说明把 patsight 装上"，你要做的就是下面四步。

英文版是同目录的 `INSTALL.en.md`，对应的 skill 是 `skills/patsight-en/`。两份是同一套内容的不同语言，只装一份。

## 1. 找到你自己的 skills 目录

不同客户端的路径不一样，用你实际的那个：

| 客户端 | 常见位置 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| 其他支持 skill 的 agent | 它自己文档里写的 skills / plugins 目录 |

不确定就查你自己的文档，不要猜一个路径然后把文件塞进去。

## 2. 把这个目录整个拷过去

```bash
# 先把占位符换成真实路径，再执行。整段包在子 shell 里：守卫失败时只结束这段脚本，
# 不会把执行它的交互式 shell 一起退掉。守卫本身是为了在路径为空时报错而不是删到
# 别处——`rm -rf "$DIR/patsight"` 在 DIR 为空时会变成删除 /patsight。
bash -euo pipefail -c '
  DIR="$1"
  [ -n "$DIR" ] && [ -d "$DIR" ] || { echo "skills 目录不存在，先确认路径"; exit 1; }
  [ -d skills/patsight ] || { echo "请在仓库根目录执行：找不到 skills/patsight"; exit 1; }
  rm -rf -- "$DIR/patsight"
  cp -r skills/patsight "$DIR/patsight"
' _ "<你的 skills 目录>"
```

**不要跳过守卫。** 如果占位符没被替换就执行，`DIR` 会是字面量 `<你的 skills 目录>`，上面的 `-d` 检查会失败并停下；没有这个检查，命令会照常执行并删掉一个你想不到的位置。

第二道守卫查的是源目录：`rm -rf` 在前，源不在仓库根目录时 `cp` 会失败，而旧版已经被删掉了——结果是两个都没有。所以删之前先确认源在。

先删再拷，不要直接 `cp -r` 覆盖：目标已存在时 `cp -r` 会拷成 `patsight/patsight`，旧的 SKILL.md 留在原地，你读到的还是上一版。

拷完应该是 `<你的 skills 目录>/patsight/SKILL.md`。`references/` 和 `scripts/` 两个子目录要一起拷，SKILL.md 里会用到它们。

## 3. 自检

```bash
bash <你的 skills 目录>/patsight/scripts/preflight.sh
```

它会检查三件事：`patsight-cli` 能不能跑、版本是否满足 `SKILL.md` 里写的要求、Key 是否形如 `xak_…`。

Key 只从 `PATSIGHT_API_KEY` 读，不接受命令行参数——Key 出现在参数里会进 shell 历史。只用 `--api-key` 的用户，做自检时临时 export 一次即可。

自检只查本地环境，不联网。Key 是否真的有效要等第一次真实调用。所以自检通过之后，如果用户手上有现成的 PDF，可以真的提交一次小文件验证；没有就别自己造一个。

## 4. 告诉用户结果

说清楚三件事：装到了哪个路径、自检过了没有、有没有需要他处理的地方（比如 CLI 没装、版本不对、没设 Key）。

不要把 Key 原文打出来。

## 装不上时

| 自检报什么 | 原因 | 让用户做什么 |
|---|---|---|
| `patsight-cli 不在 PATH 上` | 没装，或者装在了别的环境 | `pip install "git+https://github.com/xtalpi-inc/patsight-cli.git"` |
| 版本不满足要求 | 装的是旧版，参数对不上 | 升级到最新版后重跑自检 |
| 没有设置 `PATSIGHT_API_KEY` | 少了环境变量 | 去 PatSight 网页的用户中心创建 Key，然后 `export PATSIGHT_API_KEY="xak_…"` |
| `不是 xak_ 开头` | 填成了别的系统的 token | 换成 PatSight 用户中心发的 Key |

## 手动装（给人看）

不想走上面流程的话，把仓库 clone 下来，自己把 `skills/patsight/` 拷到目标目录，再跑一次 `<你的 skills 目录>/patsight/scripts/preflight.sh` 确认。装完 `SKILL.md` 就是使用说明。

## 装的是测试版时（合并进 main 之前）

上面所有命令默认装 main 分支。测试期 main 上还没有这个 skill，也没有 API Key 支持，照默认命令走会卡在「版本不满足要求」——main 是 0.1.2，而 `SKILL.md` 要求 `>=0.2`。这时每一步都要带上分支：

```bash
git clone -b feature/api-key https://github.com/xtalpi-inc/patsight-cli.git
pip install "git+https://github.com/xtalpi-inc/patsight-cli.git@feature/api-key"
```

装 CLI 时 `@feature/api-key` 不能省。少了它拿到的是 main 的 0.1.2，自检报版本不符，而报错里那句「升级到最新版」指向的仍是 main 的地址，升不上去。合并之后这一节可以删掉。
