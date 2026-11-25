# Python 数据处理与表格生成 skill

## 什么时候用
用户要求：生成表格、处理数据、统计计算、画图表、分析 CSV/Excel、数据可视化、做报告图表时激活。

## 怎么用
1. 用 `run_command` 调用 Python（命令前加 `python`）
2. 处理数据优先用 pandas（已安装）；画图用 matplotlib
3. 生成表格：
   - 简单表格 → 用 pandas 输出 markdown 表格给用户看
   - 要保存成文件 → 存成 CSV 或 Excel（openpyxl）
4. 数据来源：可先用 `query_database_sql` / `query_lot_param_stats` / `get_yield_stats` 直接从数据库查询，再交给 Python (`openpyxl`) 处理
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