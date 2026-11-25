---
name: python-data-processing
description: Python 数据处理与表格生成 skill
whenToUse: "用户要求：生成表格、处理数据、统计计算、画图表、分析 CSV/Excel、数据可视化、做报告图表时激活。"
---

# Python 数据处理与表格生成 skill

## 什么时候用
用户要求：生成表格、处理数据、统计计算、画图表、分析 CSV/Excel、数据可视化、做报告图表时激活。

## 怎么用
1. 用 `run_command` 调用 Python（命令前加 `python`）
2. 处理数据优先用 pandas（已安装）；画图用 matplotlib
3. 生成表格：
   - 简单表格 → 用 pandas 输出 markdown 表格给用户看
   - 要保存成文件 → 存成 CSV 或 Excel（openpyxl）
4. 数据来源：可先用 `query_tms_data` / `get_yield_stats` 查库，再交给 Python 处理
5. 输出要给用户**可读的结论**，不只贴代码

## 常用命令模板
```bash
# 读 CSV 并统计
python -c "
import pandas as pd
df = pd.read_csv('data.csv')
print(df.describe())
print(df.groupby('chip').agg({'pass': 'sum', 'fail': 'sum'}))
"

# 生成 Excel 表格
python -c "
import pandas as pd
df = pd.DataFrame({'产品': ['HL850L','HL851L'], '良率': [95.2, 98.1]})
df.to_excel('output.xlsx', index=False)
print('已生成 output.xlsx')
"
```

## 注意
- 命令里中文用单引号包裹，避免编码问题
- 一次命令别太长（>500 字符拆成多步）
- 生成的文件路径告诉用户，方便他打开

## 输出与交付规范（2026-11-13 用户确认）
- **交付文件（Excel/图片等）默认保存到服务器 Temp 目录 `/app/data/Temp`**（= 本地 `D:\ChipAgent\data\Temp`，用户可在 Windows 资源管理器直接看到）。该目录文件保留 **7 天**，超期由清理守护自动删除；除该目录外不要在服务器其他位置建临时文件。
- 文件生成后**必须调用 `present` 工具推送**：对话中的文件卡片带有「下载」按钮，用户点击即可通过浏览器下载。
- 查询数据库时直连 `http://backend:8000`（默认的 127.0.0.1:8000 不可达），详见「DataBase查询」技能。