# 竞品多维横向对标分析（`competitive-analysis-skill`）

面向市场研究、战略规划与大客户销售人员，跨工商、专利、商标、资质、招投标、经营与舆情七个维度，对主企业与多家指定竞争对手开展同口径定量对比，自动产出交互网页看板、A4 PDF 报告、横向对标 Excel、16:9 图文 PPTX 汇报、文字速报与 `data.json`。

## 一句话安装

```bash
pip install -r competitive-analysis-skill/requirements.txt

# （可选）配置远端各业务域 MCP 服务地址与令牌；未配置时自动连接本地 handaas-mcp-server
export ENTERPRISE_MCP_URL="https://mcp.handaas.com/enterprise/enterprise_bigdata"
export ENTERPRISE_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `*_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。

## 使用方法

### 1. 离线样例快速验证（不消耗接口额度）

```bash
python3 competitive-analysis-skill/scripts/collect_data.py \
  --enterprise "宁德时代新能源科技股份有限公司" \
  --competitors "比亚迪股份有限公司,惠州亿纬锂能股份有限公司" \
  --dry-run \
  --output-dir competitive-analysis-skill/output/v2/dry_demo \
  --build
```

### 2. 真实企业多竞品对比（含 PDF 与 PPTX）

```bash
python3 competitive-analysis-skill/scripts/collect_data.py \
  --enterprise "宁德时代新能源科技股份有限公司" \
  --competitors "比亚迪股份有限公司,惠州亿纬锂能股份有限公司" \
  --max-pages 1 \
  --output-dir competitive-analysis-skill/output/v2/comp_case \
  --build --pdf
```

### 3. 交付质量检查

```bash
python3 competitive-analysis-skill/scripts/verify_gate.py \
  --dir competitive-analysis-skill/output/v2/comp_case
```

## 输出文件

- `竞品多维业态攻防沙盘_<主企业>.html` / `.pdf`：含 7 维雷达图、专利与发明占比图、招投标对比图与销售对比卡。
- `竞品多维横向对标矩阵_<主企业>.xlsx`：全量指标与结构性质量比率对比矩阵、样本均值与极值对照。
- `竞品多维业态攻防汇报_<主企业>.pptx`：10 页图文汇报文稿（内嵌高清统计图表）。
- `竞品攻防速报_<主企业>.md`：精简结论与核心指标速览。
- `data.json`：结构化清洗数据包。
