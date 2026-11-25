---
name: project-doc-reading
description: 项目文档阅读
---

---
name: 项目文档阅读
trigger: 用户要求阅读项目中的datasheet/规格书/原理图/文档时，需要从PDF/DOCX提取文本
description: 教ChipAgent如何用Python读取PDF(pymupdf)和DOCX(python-docx)文件，提取文本内容供后续分析。
keywords: PDF, DOCX, 文档, datasheet, 规格书, 原理图, pymupdf, python-docx, 提取文本
---

**关键词：PDF、DOCX、文档、datasheet、规格书、原理图、pymupdf、python-docx、提取文本**

**什么时候用：** 用户要求阅读项目中的datasheet/规格书/原理图/文档，需要从PDF或DOCX文件中提取文本时。

# 项目文档阅读 — PDF/DOCX 文本提取

## 适用场景

当用户要求阅读项目中的文档（datasheet/规格书/原理图/测试方案等）时，文档可能是 PDF 或 DOCX 格式，不能直接用 `run_command` 读取。

## 操作步骤

### 1. 找到文档路径

项目文档在 `self.current_project.get('docs_dir')` 目录下。先列目录：
```python
import os
docs_dir = self.current_project.get('docs_dir', '')
if docs_dir and os.path.isdir(docs_dir):
    files = os.listdir(docs_dir)
    print(files)
```

### 2. 读取 PDF 文件

使用 `run_python` 工具，传入以下代码：
```python
import fitz
doc = fitz.open("文件路径.pdf")
for page in doc:
    print(page.get_text())
doc.close()
```

### 3. 读取 DOCX 文件

使用 `run_python` 工具，传入以下代码：
```python
import docx
d = docx.Document("文件路径.docx")
for p in d.paragraphs:
    if p.text.strip():
        print(p.text)
```

### 4. 提取关键信息

从文档中提取以下信息用于生成测试程序：
- 引脚定义（Pin Name / Pin Number / Pin Type）
- 测试条件（Test Conditions / Specification）
- 电气参数（Electrical Characteristics）
- 原理图连线（确定每个引脚接哪个板卡通道）

### 5. 生成测试程序

提取到引脚定义和测试条件后，参考 `ATE测试程序生成` skill 和 `编程参考-编码规范` skill 生成 C++ 测试代码。特别注意：
- 引脚到板卡通道的映射（从原理图获取）
- 测试限值（从datasheet获取）
- 使用标准函数模板（OS/Leakage/IQ/RDSON）

## 注意事项

- pymupdf 和 python-docx 库已安装，可直接使用
- 提取的文本可能包含表格，注意保留表格结构信息
- 原理图PDF提取的文本可能缺少图形信息，但引脚标注和网络标号通常可提取