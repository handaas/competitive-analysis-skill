# 竞品多维横向对标分析（`competitive-analysis-skill`）

面向市场研究、战略规划与销售团队，按相同单位和时间范围比较研究企业与指定或按相似项目纳入的企业。交付**离线 HTML、16:9 汇报 PPTX 与 `data.json`**。

## 核心亮点

- **两家企业对照**。HTML 把发明授权、累计中标、在招岗位等公开指标并列。PPTX 采用象牙白底和朱砂色双带插画。两家企业逐项并列，差值取绝对值，比例差值根据原始计数推算，标明“约”和百分点。
- **同业样本比较**。HTML 呈现研究企业与纳入比较的各家企业。PPTX 采用深青色封面和立体柱形插画。比较页用竖线标出研究企业，用灰色线段表示同行披露区间，同时列出有数据的同行家数。只有各家数据齐全且数值严格高于或低于所有同行时，才在标题中作此判断。
- **终端采购方与样本范围**。共同或单独出现的采购方按本次所获标讯明细统计，排除招标代理机构，区分中标、候选与采购角色。说明各企业样本量、可识别的终端采购方范围及缺项。共同采购方按已匹配的单位统计，相同标段或合作关系另行核对。
- **同赛道竞品自动发现（`--auto-peers`）**：仅输入 1 家锚点企业即可自动发现并拉取前 1–4 家同赛道竞争对手对标。
- **比较指标**。专利、商标、资质认定、累计中标和在招岗位按同一统计口径并列。当前或近 12 个月的司法记录与历史记录分列。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 competitive-analysis-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/competitive-analysis-skill
   国内环境：https://gitee.com/handaas/competitive-analysis-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：按本 README「运行环境与接入说明」配置所需多域地址变量（ENTERPRISE_MCP_URL、ENTERPRISE_OPERATION_MCP_URL、ENTERPRISE_RISK_MCP_URL、PATENT_MCP_URL、TRADEMARK_MCP_URL、BIDDING_MCP_URL、NEWS_MCP_URL、QUALIFICATION_MCP_URL、RECRUITMENT_MCP_URL；平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 COMPETITIVE_ANALYSIS_MCP_TOKEN 仅作为本 Skill 专属环境变量 COMPETITIVE_ANALYSIS_MCP_TOKEN 注入运行 Python 的进程（支持各域独立 Token 覆盖），不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 离线交互 HTML 看板、16:9 汇报 PPTX（.pptx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

COMPETITIVE_ANALYSIS_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 competitive-analysis-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r competitive-analysis-skill/requirements.txt
python3 competitive-analysis-skill/scripts/install_charts.py

# （可选）配置远程多域在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export ENTERPRISE_MCP_URL="https://mcp.handaas.com/enterprise/enterprise_bigdata"
export ENTERPRISE_OPERATION_MCP_URL="https://mcp.handaas.com/operation_insight/operation_insight_bigdata"
export ENTERPRISE_RISK_MCP_URL="https://mcp.handaas.com/enterprise_risk/enterprise_risk_insight"
export PATENT_MCP_URL="https://mcp.handaas.com/patent/patent_bigdata"
export TRADEMARK_MCP_URL="https://mcp.handaas.com/trademark/trademark_bigdata"
export BIDDING_MCP_URL="https://mcp.handaas.com/bidding/bidding_bigdata"
export NEWS_MCP_URL="https://mcp.handaas.com/news/news_bigdata"
export QUALIFICATION_MCP_URL="https://mcp.handaas.com/qualification/qualification_bigdata"
export RECRUITMENT_MCP_URL="https://mcp.handaas.com/recruiting/recruiting_bigdata"
export COMPETITIVE_ANALYSIS_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `competitive-analysis-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `COMPETITIVE_ANALYSIS_MCP_TOKEN`（及按需配置的各域 `*_MCP_TOKEN`）由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；PPTX 汇报依赖 `python-pptx`，图表沿用离线 ECharts 配置并经本地浏览器光栅化嵌入。
- **多域远程在线接入（推荐）**：本融合 Skill 通过 `scripts/multi_mcp_client.py` 并行直连 9 个业务域 MCP 服务：工商与股权（`ENTERPRISE_MCP_URL`）、企业经营（`ENTERPRISE_OPERATION_MCP_URL`）、企业风险（`ENTERPRISE_RISK_MCP_URL`）、专利（`PATENT_MCP_URL`）、商标（`TRADEMARK_MCP_URL`）、招投标（`BIDDING_MCP_URL`）、企业舆情（`NEWS_MCP_URL`）、资质认证（`QUALIFICATION_MCP_URL`）、招聘用工（`RECRUITMENT_MCP_URL`）。统一通过 `COMPETITIVE_ANALYSIS_MCP_TOKEN` 提供专属令牌（也支持按域单独设置对应 `*_MCP_TOKEN` 覆盖），且客户端直接读取进程环境变量。
- **本地 STDIO 联调（可选）**：未配置对应域的远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起同级 `handaas-mcp-server` 下对应服务，网关凭据仅留在服务端 `.env` 中；可使用 `MultiMcpClient` 逐域检查 `list_tools` 元数据。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **交付质量强门禁**：每次构建由 `scripts/verify_gate.py` 自动核验文件组合、离线 SVG 与内联 JS 语法（`node --check`）、PPTX 版式与跨文件指标一致性，以及零内部工程术语泄露。

## 使用方法

### 1. 离线样例快速验证（不消耗接口额度）

```bash
python3 competitive-analysis-skill/scripts/collect_data.py \
  --enterprise "宁德时代新能源科技股份有限公司" \
  --competitors "比亚迪股份有限公司,惠州亿纬锂能股份有限公司" \
  --dry-run \
  --output-dir competitive-analysis-skill/output/dry_demo \
  --build
```

### 2. 指定竞品多维实采对比

```bash
python3 competitive-analysis-skill/scripts/collect_data.py \
  --enterprise "深圳迈瑞生物医疗电子股份有限公司" \
  --competitors "上海联影医疗科技股份有限公司" \
  --output-dir competitive-analysis-skill/output/comp_mindray_uih \
  --build
```

### 3. 自动发现同赛道竞品对标（`--auto-peers`）

```bash
python3 competitive-analysis-skill/scripts/collect_data.py \
  --enterprise "深圳迈瑞生物医疗电子股份有限公司" \
  --auto-peers 2 \
  --output-dir competitive-analysis-skill/output/comp_auto_peers \
  --build
```

### 4. 交付检查

```bash
python3 competitive-analysis-skill/scripts/verify_gate.py \
  competitive-analysis-skill/output/comp_mindray_uih
```

## 最终输出文件与检查项

`verify_gate.py` 检查 3 项文件的组合、HTML 离线 SVG 与内联脚本、数据洞察与展开的文末附录、PPTX 页数及正文中的图表数量（封面插图不计）、跨文件核心指标一致性和可见文本。修改版式时另核对对应网页首屏、明细筛选与打印，以及 PPTX 的封面、比较页和样本说明。

- `竞争对手指标对比_<主企业>.html` 包含数据洞察、离线 SVG、近期与历史风险、采购方样本、可筛选的公开指标和 CSV 导出。关闭脚本时保留正文与静态图，支持浏览器 A4 打印，文末直接展开口径与术语。
- `竞争对手比较分析报告_<主企业>.pptx` 为 16:9 横版汇报。先讲关键差异，再按现有资料对照专利、中标和招聘情况。图表与网页使用同一份指标数据，按投影尺寸绘制，企业名称和数值可编辑。附录按主题保留各家原值。横杠表示缺少披露值，零值照录。
- `data.json`：结构化清洗数据包（含 `data_insights`、`risk_dual_track`、`bidding_overlap` 与 `quality_report`）。

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 宁德时代新能源科技股份有限公司 竞品多维对标与攻防分析（1 vs 2） | `multi_benchmark` | [HTML](examples/comp_catl_2peers/竞争对手指标对比_宁德时代新能源科技股份有限公司.html) · [PPT](examples/comp_catl_2peers/竞争对手比较分析报告_宁德时代新能源科技股份有限公司.pptx) · [JSON](examples/comp_catl_2peers/data.json) · [说明](examples/comp_catl_2peers/README.md) |
| 深圳迈瑞生物医疗电子股份有限公司 竞品多维对标与攻防分析（1 vs 1） | `multi_benchmark` | [HTML](examples/comp_mindray_uih/竞争对手指标对比_深圳迈瑞生物医疗电子股份有限公司.html) · [PPT](examples/comp_mindray_uih/竞争对手比较分析报告_深圳迈瑞生物医疗电子股份有限公司.pptx) · [JSON](examples/comp_mindray_uih/data.json) · [说明](examples/comp_mindray_uih/README.md) |

## 目录结构与延伸阅读

```text
competitive-analysis-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规格说明
│   ├── dimension-matrix.md        # 维度矩阵
│   └── evidence-scoring.md        # 证据评分模型
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── multi_mcp_client.py        # 多域 MCP 并行直连客户端
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [交付物规格说明（`competitive-analysis-skill`）](references/deliverable-spec.md)
- [维度矩阵](references/dimension-matrix.md)
- [证据评分模型](references/evidence-scoring.md)
