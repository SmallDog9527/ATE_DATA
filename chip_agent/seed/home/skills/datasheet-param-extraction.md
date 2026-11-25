---
name: datasheet-param-extraction
description: Datasheet 参数提取 skill
whenToUse: "用户要求：查看芯片 datasheet、查引脚定义、查电气参数、查最大额定值、查典型应用电路、对比芯片规格时激活。"
---

# Datasheet 参数提取 skill

## 什么时候用
用户要求：查看芯片 datasheet、查引脚定义、查电气参数、查最大额定值、查典型应用电路、对比芯片规格时激活。

## 怎么用
1. 先 `query_knowledge` 检索知识库（问芯片型号 + 参数关键词）
2. 知识库没有 → 用 `run_command` 调 Python 提取 PDF 全文：
   ```bash
   python -c "
   import fitz
   doc = fitz.open('datasheet.pdf')
   for i,page in enumerate(doc):
       print(f'--- 第{i+1}页 ---')
       print(page.get_text())
   "
   ```
3. 从提取的文字里整理关键参数

## 提取要点
- **绝对最大额定值**（Absolute Maximum Ratings）：电压/电流/温度上限
- **推荐工作条件**（Recommended Operating Conditions）
- **电气特性**（Electrical Characteristics）：Vcc、Vout、Iout、精度、纹波
- **引脚定义**（Pin Description）：引脚号、名称、功能
- **开关频率、效率、保护功能**（OCP/OVP/OTP/SCP）

## 回答格式
用表格整理，例：
```
| 参数 | 符号 | 最小值 | 典型值 | 最大值 | 单位 |
| 输入电压 | VIN | 2.7 | 5 | 5.5 | V |
| 输出电流 | IOUT | - | 3 | - | A |
```

## 注意
- PDF 是扫描版（无文字层）时，get_text() 返回空，需提示用户用 OCR 或手动
- 引用数据要带来源页数，方便核对