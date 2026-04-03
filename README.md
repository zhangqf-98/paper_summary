# PaperScope 论文雷达

PaperScope 是一个用于实时抓取、筛选、评分和导出学术论文的 Python 工具，支持本地 Web 界面和 CLI。

## 功能概览

- 多来源抓取：arXiv、NeurIPS、ICML（OpenReview 主源，PMLR 回退）、JMLR、PubMed
- 自动评分：按新近性、来源权重、创新性、可获取性、引用估计综合排序
- 可选大模型增强：标题/摘要翻译与结构化点评
- 导出能力：Markdown、Word
- Web 界面：参数可视化配置、Top5 卡片浏览、一键导出

## 快速开始

```bash
cd paper_summary
python3 realtime_papers_cli.py
```

默认打开本地页面：

- http://127.0.0.1:8780

## CLI 示例

```bash
cd paper_summary
python3 realtime_papers_cli.py \
  --mode once \
  --sources arXiv,NeurIPS,ICML,JMLR,PubMed \
  --pubmed-query "transfusion,sepsis" \
  --max-results 8 \
  --date-from 2025-01-01 \
  --export-path ./outputs/paperscope_latest_papers.md
```

## 详细说明

完整文档见：

- [README_latest_papers.md](README_latest_papers.md)

## 界面展示

<img width="1401" height="1030" alt="image" src="https://github.com/user-attachments/assets/a7bc2d8f-2e7d-42a2-a5d4-2e5ab293c678" />

- 搜索结束后依据得分返回top5

<img width="1439" height="948" alt="image" src="https://github.com/user-attachments/assets/9f93d27d-173b-439a-83a0-c1a6f4dd4d81" />


