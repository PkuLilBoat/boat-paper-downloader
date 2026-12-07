<img src="assets/community-banner.png" alt="AI时代的学习和创作" width="680">

<table><tr><td width="180"><img src="assets/wechat.jpg" alt="微信交流二维码" width="156"></td><td>扫描二维码，加入终身学习者社群、交流群。<br>一起交流 AI、知识管理与效率工具。<br>公众号同名：湖畔的赛博格</td></tr></table>

---

# BOAT Paper Downloader

[English](README.md) | 简体中文

从 DOI 清单到本地论文全文：批量尝试开放获取、出版社直连与浏览器辅助路线，保留成功的 PDF，默认通过本地 MinerU 转成 Markdown，并记录未完成项。

这是 `paper-downloader` Skill 的公开发布副本。GitHub 仓库及公开 Skill 名称使用 `boat-paper-downloader`；脚本名、结果 schema 和 `p0_import_source: paper-downloader` 保留原标识，兼容已有调用。

## 能做什么

- 输入一篇或多篇论文的 DOI，批量获取 PDF。
- 并行尝试开放获取与出版社 HTTP；失败后使用已有可用代理、受限并发的浏览器回退，以及源码中保留的最终 Sci-Hub 回退。
- 校验 PDF，记录失败与需要人工处理的情况；不保证每篇论文都能获取。
- 默认将成功下载的 PDF 转为同名 Markdown，正文图片放入 `images/`。
- 可选执行重命名、去重、SQLite 索引、文献集合管理和中英交错翻译。

默认只写入指定下载目录。正式文献库整理需要显式使用相应参数，并遵守使用者自己的入库规则。需要机构登录的来源须自行配置有效访问权限；仓库不附带任何登录状态。

## 安装

核心下载协调器需要 Python 3.10+，支持 macOS / Linux（使用 Unix `fcntl` 文件锁）。浏览器辅助需要 Playwright。

```bash
git clone https://github.com/PkuLilBoat/boat-paper-downloader.git
cd boat-paper-downloader
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
```

作为 Codex / Claude Skill 使用时，将此目录放入客户端支持的 Skill 目录，或建立到此目录的链接；入口为 [SKILL.md](SKILL.md)。

### 可选依赖

- PDF → Markdown：另行安装提供 `magic-pdf` 命令的 MinerU 版本及模型。当前转换包装器按 Apple Silicon 的 MPS 环境配置，其他设备需适配转换环境；缺少转换器会明确记录转换失败，不会悄悄换成其他提取方式。
- 翻译：`scripts/translate_markdown.py` 需要已安装并登录的 `codex` CLI。
- Finder 标签：仅 macOS 适用。

## 快速使用

下载并默认转换：

```bash
python scripts/scihub_downloader.py ./papers 10.1037/0022-3514.73.2.345
```

先验证下载链、暂不进行格式转换：

```bash
python scripts/scihub_downloader.py ./papers 10.1037/0022-3514.73.2.345 --no-convert
```

批量下载并写出结果清单：

```bash
python scripts/scihub_downloader.py ./papers \
  10.1037/0022-3514.73.2.345 10.1016/j.paid.2007.07.016 \
  --concurrency 2 --result-json ./download-result.json
```

默认输出结构：

```text
papers/
└── <doi-safe-stem>/
    ├── <doi-safe-stem>.pdf
    ├── <doi-safe-stem>.md
    └── images/
```

PDF 获取与 Markdown 转换分别记录结果。PDF 已下载不代表转换成功；以结果清单中的各阶段状态为准。

## 本地配置与数据

- [local/institution_login.example.json](local/institution_login.example.json) 只含占位符。需要时复制为 `local/institution_login.private.json`，自行填写；实际文件已被 Git 忽略。
- `browser_profile/`、`logs/`、运行清单、下载文件和数据库均属于本地数据，不进入公开仓库。
- 默认文献库路径为 `~/Documents/PAPER/Papers`。整理工具支持的 `--library-dir` / `--destination-dir` 参数以对应脚本 `--help` 为准；运行整理、移动或去重前先查看实际目标，支持预演的命令先用 `--dry-run`。
- PDF 下载不会自动把文件搬进正式文献库；`--organize-after-download` 才开启该交接。
- 个人 Obsidian Rule 文件与 Skill 管理台账不随仓库发布；使用者应采用自己的命名、分类和来源规则。
- 现已用完整版替换本仓库此前的精简发行：包含跨任务站点记忆、复核后的 HTTP 路线排序、逐站点笔记生成及通用策略手册。每次安装从空的个人账本开始，不携带作者的原始任务历史。
- 协调者 CLI 自动写入 `logs/site-strategy-events.jsonl` 并生成 `docs/sites/` 下的主机策略页；worker 和 Python API 调用者的清单需要协调者显式导入。账本、证据和生成的主机页留在本机；受版本管理的初始索引运行后可能变成个人生成索引，分享 fork 前应审阅 Git 变更。
- 策略事件会移除 URL 中的账号、查询参数和片段，并使用字段白名单；原因说明、证据文件等自由文本仍不能放入秘密。凭据、浏览器状态、本机私有配置及作者的个人下载历史不随发行物发布。
- PDF 获取成功仍需核对身份、版本与全文完整性，之后才能正式入库；具体操作见 Skill 验收流程。

## 站点记忆如何生效

续做前读取[策略手册](docs/site-strategy-playbook.md)和[主机索引](docs/sites/INDEX.md)。PDF 落盘只记录 `candidate`；只有实际完成身份、版本与全文完整性复核，并提供证据文件和当前 PDF 的 SHA-256，才能记录 `verified`。脚本检查字段、证据文件及哈希，不会自行判断人工复核内容是否属实。

后续 HTTP 出版商请求会重新读取账本：同一主机、同一访问环境下至少两个不同 DOI 的有效复核，才给已有方法增加权重；错文或不完整的 `rejected` 记录降低权重。排序只调整该主机原有候选位置，保留所有回退。单次成功、未复核下载和只有落地页的记录都不能提升路线。这是基于证据的排序，不是模型训练；不会执行 Markdown，也不会自动改变浏览器处理器或 OA 数据源顺序，后两者由 Agent 读取经验后决定下一次受支持尝试。

```bash
python scripts/site_strategy_registry.py ingest-results ./runs/worker-1.json
python scripts/site_strategy_registry.py record ./runs/observation.json
```

每份 worker/API 清单须在协调者回退前导入；不变的清单重复导入不会重复追加事件。复核 JSON 格式和独立账本参数见策略手册。

完整版也恢复了 `scripts/update_p0_metadata.py`：先核对标题与 DOI，默认预演，写入时备份。PyYAML 已列入依赖；可使用保存的 `s2` 响应，或自行安装兼容 `s2` 命令。不依赖作者的私人 Obsidian 路径，详见 [P0 元数据流程](docs/p0-metadata.md)。

## 文档

- [浏览器会话配置](docs/institutional-browser.md)
- [机构登录配置](docs/institutional-login-automation.md)
- [知网下载衔接](docs/cnki-download-integration.md)
- [下载流程与验收](docs/technical-background.md)
- [站点记忆与通用策略](docs/site-strategy-playbook.md)
- [经核对的书目元数据](docs/p0-metadata.md)
- [文献库组织](docs/library-organization.md)
- [Markdown 翻译](docs/markdown-translation.md)

已配置处理器不代表当前网站一定可访问，也不代表使用者拥有机构访问权限。

## 测试

```bash
python -m unittest discover -s tests -v
```

测试主要使用临时文件与模拟网络响应；不代表所有出版社登录、真实 DOI 获取、MinerU 模型或翻译服务均已在线验收。

## 发布说明

本次以本机完整实现的机制更新同一公开仓库，采用通用路径与可公开的出版社策略。作者的运行账本、生成的逐站点个人历史、浏览器 profile、凭据、数据库及私人笔记不打包；使用者在自己的电脑上积累自己的记忆。不需要付费激活，也不重写已发布 Git 历史。

## 许可证与第三方来源

仓库当前未指定开源许可证。机构下载器的源码注释注明参考了 Zotero 的全文查找逻辑和站点 translator；尚未完成第三方代码来源与许可证核对，因此本次不为整个仓库统一添加 MIT 声明。来源说明见 [机构下载器](scripts/institutional_downloader.py) 和 [Zotero 集成研究](docs/zotero-integration-research.md)。

Python 依赖以及外部 MinerU、Codex CLI 的许可证由各自项目维护；论文及下载内容的权利不属于本仓库的软件授权范围。

## 交流与反馈

问题与建议也欢迎通过本仓库的 [GitHub Issues](https://github.com/PkuLilBoat/boat-paper-downloader/issues) 提交。扫码交流为可选入口，不影响工具使用。
