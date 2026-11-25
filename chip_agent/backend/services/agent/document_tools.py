# -*- coding: utf-8 -*-
"""
文档读取工具（document_tools）

支持格式：
- .pdf        → pymupdf 提取每页文字
- .docx       → mammoth 转 markdown（含图片提取）
- .doc/.wps   → win32com 调 Word（Windows）
- .xlsx       → openpyxl
- .xls        → xlrd
- .pptx       → python-pptx
- .ppt        → win32com 调 PowerPoint（Windows）
- .odt        → odfpy 提取文本
- .ods        → odfpy 提取表格
- .odp        → odfpy 提取幻灯片
- .rtf        → striprtf 转纯文本
- .html/.htm  → BeautifulSoup 提取纯文本
- .json       → json.loads + 格式化
- .xml        → lxml 提取纯文本
- .txt/.md/.csv/.log → 直接读文本
"""
import os
import json as _json
import zipfile
import tempfile


def _read_pdf(path, max_chars=60000):
    """用 pymupdf 提取 PDF 全文（按页拼接），限制总长度"""
    try:
        import fitz  # pymupdf
    except ImportError:
        return "", "未安装 pymupdf，无法读取 PDF"
    try:
        doc = fitz.open(path)
        parts = []
        for i, page in enumerate(doc):
            text = page.get_text()
            if text:
                parts.append(f"[第{i+1}页]\n{text}")
        doc.close()
        full = "\n\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 PDF 失败：{e}"


def _read_docx(path, max_chars=60000):
    """用 python-docx 提取 Word 段落文字"""
    try:
        import docx
    except ImportError:
        return "", "未安装 python-docx，无法读取 Word"
    try:
        d = docx.Document(path)
        parts = []
        for para in d.paragraphs:
            t = para.text.strip()
            if t:
                parts.append(t)
        # 表格内容
        for table in d.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                parts.append(" | ".join(cells))
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 Word 失败：{e}"


def _read_xlsx(path, max_chars=60000):
    """用 openpyxl 提取 Excel 表格文字（逐 sheet 逐行），仅支持 .xlsx"""
    try:
        import openpyxl
    except ImportError:
        return "", "未安装 openpyxl，无法读取 Excel"
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"[Sheet: {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) for c in row if c is not None]
                if cells:
                    parts.append(" | ".join(cells))
        wb.close()
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 Excel 失败：{e}"


def _read_xls(path, max_chars=60000):
    """用 xlrd 提取老版 .xls 表格文字（逐 sheet 逐行）"""
    try:
        import xlrd
    except ImportError:
        return "", "未安装 xlrd，无法读取 .xls 老格式 Excel"
    try:
        wb = xlrd.open_workbook(path)
        parts = []
        for i in range(wb.nsheets):
            ws = wb.sheet_by_index(i)
            parts.append(f"[Sheet: {ws.name}]")
            for r in range(ws.nrows):
                cells = []
                for c in range(ws.ncols):
                    val = ws.cell_value(r, c)
                    if val != '' and val is not None:
                        cells.append(str(val))
                if cells:
                    parts.append(" | ".join(cells))
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 .xls 失败：{e}"


def _read_pptx(path, max_chars=60000):
    """用 python-pptx 提取 PPT 每页文字"""
    try:
        import pptx
    except ImportError:
        return "", "未安装 python-pptx，无法读取 PPT"
    try:
        prs = pptx.Presentation(path)
        parts = []
        for i, slide in enumerate(prs.slides):
            texts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        texts.append(t)
            if texts:
                parts.append(f"[第{i+1}页]\n" + "\n".join(texts))
        full = "\n\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 PPT 失败：{e}"


def _read_text(path, max_chars=60000):
    """读纯文本文件（自动处理编码）"""
    try:
        full = ""
        for enc in ('utf-8', 'gbk', 'utf-8-sig', 'latin-1'):
            try:
                with open(path, 'r', encoding=enc) as f:
                    full = f.read()
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取文本失败：{e}"


def _read_html(path, max_chars=60000):
    """用 BeautifulSoup 提取 HTML 纯文本"""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return "", "未安装 beautifulsoup4"
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            html = f.read()
        soup = BeautifulSoup(html, 'html.parser')
        # 去掉 script/style 标签
        for tag in soup(['script', 'style', 'meta', 'link']):
            tag.decompose()
        full = soup.get_text(separator='\n', strip=True)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 HTML 失败：{e}"


def _read_json(path, max_chars=60000):
    """读 JSON 文件并格式化输出"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = _json.load(f)
        full = _json.dumps(data, ensure_ascii=False, indent=2)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 JSON 失败：{e}"


def _read_xml(path, max_chars=60000):
    """用 lxml 提取 XML 纯文本"""
    try:
        from lxml import etree
    except ImportError:
        # 降级用标准库
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(path)
            root = tree.getroot()
            parts = []
            for elem in root.iter():
                if elem.text and elem.text.strip():
                    parts.append(f"[{elem.tag}] {elem.text.strip()}")
            full = "\n".join(parts)
            if len(full) > max_chars:
                full = full[:max_chars] + "\n\n...(内容过长已截断)"
            return full, None
        except Exception as e2:
            return "", f"读取 XML 失败：{e2}"
    try:
        tree = etree.parse(path)
        root = tree.getroot()
        parts = []
        for elem in root.iter():
            tag = etree.QName(elem.tag).localname if isinstance(elem.tag, str) else str(elem.tag)
            if elem.text and elem.text.strip():
                parts.append(f"[{tag}] {elem.text.strip()}")
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 XML 失败：{e}"


def _read_rtf(path, max_chars=60000):
    """用 striprtf 把 RTF 转纯文本"""
    try:
        from striprtf.striprtf import rtf_to_text
    except ImportError:
        return "", "未安装 striprtf"
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            rtf = f.read()
        full = rtf_to_text(rtf)
        full = full.strip()
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 RTF 失败：{e}"


def _read_odt(path, max_chars=60000):
    """用 odfpy 提取 ODT 文本"""
    try:
        from odf.opendocument import load
        from odf.text import P as TextP
    except ImportError:
        return "", "未安装 odfpy"
    try:
        doc = load(path)
        parts = []
        for elem in doc.getElementsByType(TextP):
            text = str(elem).strip()
            if text:
                parts.append(text)
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 ODT 失败：{e}"


def _read_ods(path, max_chars=60000):
    """用 odfpy 提取 ODS 表格"""
    try:
        from odf.opendocument import load
        from odf.table import Table, TableRow, TableCell
        from odf.text import P as TextP
    except ImportError:
        return "", "未安装 odfpy"
    try:
        doc = load(path)
        parts = []
        tables = doc.getElementsByType(Table)
        for tbl in tables:
            tbl_name = tbl.getAttribute('name') or ''
            if tbl_name:
                parts.append(f"[Sheet: {tbl_name}]")
            rows = tbl.getElementsByType(TableRow)
            for row in rows:
                cells = row.getElementsByType(TableCell)
                cell_texts = []
                for cell in cells:
                    cell_text = []
                    for p in cell.getElementsByType(TextP):
                        t = str(p).strip()
                        if t:
                            cell_text.append(t)
                    if cell_text:
                        cell_texts.append(" ".join(cell_text))
                if cell_texts:
                    parts.append(" | ".join(cell_texts))
        full = "\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 ODS 失败：{e}"


def _read_odp(path, max_chars=60000):
    """用 odfpy 提取 ODP 幻灯片文本"""
    try:
        from odf.opendocument import load
        from odf.text import P as TextP
        from odf.draw import Page as DrawPage
    except ImportError:
        return "", "未安装 odfpy"
    try:
        doc = load(path)
        parts = []
        pages = doc.getElementsByType(DrawPage)
        for idx, page in enumerate(pages):
            texts = []
            for p in page.getElementsByType(TextP):
                t = str(p).strip()
                if t:
                    texts.append(t)
            if texts:
                parts.append(f"[第{idx+1}页]\n" + "\n".join(texts))
        full = "\n\n".join(parts)
        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取 ODP 失败：{e}"


def _read_win32com(path, max_chars=60000, app_name='Word'):
    """用 win32com 调 Word/Excel/PowerPoint 读老格式文件（仅 Windows）"""
    try:
        import win32com.client
        import pythoncom
    except ImportError:
        return "", f"未安装 pywin32，无法读取老格式文件（需要 Word/Excel/PowerPoint）"
    app = None
    doc_obj = None
    try:
        pythoncom.CoInitialize()
        abs_path = os.path.abspath(path)
        if app_name == 'Word':
            app = win32com.client.Dispatch('Word.Application')
            app.Visible = False
            doc_obj = app.Documents.Open(abs_path, ReadOnly=True)
            full = doc_obj.Content.Text
            doc_obj.Close(False)
            doc_obj = None
            app.Quit()
            app = None
        elif app_name == 'Excel':
            app = win32com.client.Dispatch('Excel.Application')
            app.Visible = False
            app.DisplayAlerts = False
            doc_obj = app.Workbooks.Open(abs_path, ReadOnly=True)
            parts = []
            for ws in doc_obj.Worksheets:
                parts.append(f"[Sheet: {ws.Name}]")
                used = ws.UsedRange
                for row in used.Rows:
                    cells = []
                    for cell in row.Cells:
                        val = cell.Value
                        if val is not None and str(val).strip():
                            cells.append(str(val))
                    if cells:
                        parts.append(" | ".join(cells))
            full = "\n".join(parts)
            doc_obj.Close(False)
            doc_obj = None
            app.Quit()
            app = None
        elif app_name == 'PowerPoint':
            app = win32com.client.Dispatch('PowerPoint.Application')
            doc_obj = app.Presentations.Open(abs_path, ReadOnly=True, WithWindow=False)
            parts = []
            for i, slide in enumerate(doc_obj.Slides):
                texts = []
                for shape in slide.Shapes:
                    if shape.HasTextFrame:
                        if shape.TextFrame.HasText:
                            texts.append(shape.TextFrame.TextRange.Text)
                if texts:
                    parts.append(f"[第{i+1}页]\n" + "\n".join(texts))
            full = "\n\n".join(parts)
            doc_obj.Close()
            doc_obj = None
            app.Quit()
            app = None
        else:
            return "", f"不支持的 app_name: {app_name}"

        if len(full) > max_chars:
            full = full[:max_chars] + "\n\n...(内容过长已截断)"
        return full, None
    except Exception as e:
        return "", f"读取失败（{app_name}）：{e}"
    finally:
        # 确保异常时 COM 对象也被清理，防进程残留
        try:
            if doc_obj is not None:
                doc_obj.Close(False)
        except Exception:
            pass
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass


def _read_zip(path, max_chars=60000):
    """解压 ZIP 并递归读取里面每个文件，返回拼接文本。"""
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        return "", f"无法打开 ZIP 文件：{e}"

    parts = []
    total = 0
    # 支持读取的扩展名（排除图片，图片不转文本）
    _text_exts = (
        '.pdf', '.docx', '.doc', '.wps', '.xlsx', '.xls',
        '.pptx', '.ppt', '.odt', '.ods', '.odp',
        '.rtf', '.html', '.htm', '.json', '.xml',
        '.txt', '.md', '.csv', '.log', '.py', '.js',
    )

    for info in zf.infolist():
        if info.is_dir():
            continue
        fname = os.path.basename(info.filename)
        ext = os.path.splitext(fname)[1].lower()
        if ext not in _text_exts:
            parts.append(f"[{fname}] （{ext} 格式，不在文本提取范围内）")
            continue
        # 解压单个文件到临时目录
        try:
            tmpdir = tempfile.mkdtemp(prefix='chipagent_zip_')
            zf.extract(info, tmpdir)
            tmp_path = os.path.join(tmpdir, info.filename)
            # 递归调用 read_document（延迟引用避免循环）
            text, err = read_document(tmp_path, max_chars=max_chars - total)
            if err:
                parts.append(f"[{fname}] 读取失败：{err}")
            else:
                header = f"{'='*40}\n📄 {fname}（{len(text)} 字）\n{'='*40}"
                parts.append(f"{header}\n{text}")
                total += len(text)
        except Exception as e:
            parts.append(f"[{fname}] 解压失败：{e}")
        finally:
            try:
                import shutil
                shutil.rmtree(tmpdir, ignore_errors=True)
            except Exception:
                pass
        if total >= max_chars:
            parts.append("\n...(ZIP 内容过长已截断)")
            break

    return "\n\n".join(parts), None


def read_document(path, max_chars=60000):
    """根据扩展名读取文档，返回 (文本, 错误)。

    返回的文本可直接插入对话让 AI 理解。
    """
    try:
        from .sandbox import is_sensitive_path
        if is_sensitive_path(path):
            return "", "拒绝读取：该路径属于凭据/密钥类敏感文件"
    except ImportError:
        pass
    ext = os.path.splitext(path)[1].lower()
    if ext == '.pdf':
        return _read_pdf(path, max_chars)
    elif ext == '.docx':
        return _read_docx(path, max_chars)
    elif ext == '.doc':
        # 老格式 .doc → 先试 win32com 调 Word
        text, err = _read_win32com(path, max_chars, 'Word')
        if err:
            # 降级提示
            return "", f".doc 老格式需要系统安装 Word：{err}"
        return text, None
    elif ext == '.wps':
        # WPS 文档 → 也用 Word COM 读
        text, err = _read_win32com(path, max_chars, 'Word')
        if err:
            return "", f".wps 格式需要系统安装 Word 或 WPS：{err}"
        return text, None
    elif ext == '.xlsx':
        return _read_xlsx(path, max_chars)
    elif ext == '.xls':
        return _read_xls(path, max_chars)
    elif ext == '.pptx':
        return _read_pptx(path, max_chars)
    elif ext == '.ppt':
        # 老格式 .ppt → win32com 调 PowerPoint
        text, err = _read_win32com(path, max_chars, 'PowerPoint')
        if err:
            return "", f".ppt 老格式需要系统安装 PowerPoint：{err}"
        return text, None
    elif ext == '.odt':
        return _read_odt(path, max_chars)
    elif ext == '.ods':
        return _read_ods(path, max_chars)
    elif ext == '.odp':
        return _read_odp(path, max_chars)
    elif ext == '.rtf':
        return _read_rtf(path, max_chars)
    elif ext in ('.html', '.htm'):
        return _read_html(path, max_chars)
    elif ext == '.json':
        return _read_json(path, max_chars)
    elif ext == '.xml':
        return _read_xml(path, max_chars)
    elif ext in ('.txt', '.md', '.csv', '.log'):
        return _read_text(path, max_chars)
    elif ext in ('.zip',):
        return _read_zip(path, max_chars)
    else:
        # 未知格式 → 尝试当纯文本读
        text, err = _read_text(path, max_chars)
        if err:
            return "", f"暂不支持读取 {ext or '该'} 类型的文件"
        return text, None


# 支持的文件扩展名（用于文件选择器过滤）
IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp')
DOC_EXTS = (
    '.pdf', '.docx', '.doc', '.wps',
    '.xlsx', '.xls',
    '.pptx', '.ppt',
    '.odt', '.ods', '.odp',
    '.rtf', '.html', '.htm',
    '.json', '.xml',
    '.txt', '.md', '.csv', '.log',
    '.zip',
)


def _read_docx_as_markdown(path, max_chars=60000):
    """用 mammoth 把 docx 转 markdown，图片保存成实际文件放 .docx 同目录。
    返回 (markdown_text, images, error)
    images = [(filename, base64_str, mime), ...]  供多模态发送
    """
    try:
        import mammoth
        import re as _re
        import base64 as _b64
    except ImportError:
        return "", [], "未安装 mammoth"

    try:
        images = []
        img_counter = [0]

        def image_converter(image):
            img_counter[0] += 1
            with image.open() as img_bytes:
                data = img_bytes.read()
            b64 = _b64.b64encode(data).decode()
            ext = image.content_type.split('/')[-1] if image.content_type else 'png'
            if ext == 'jpeg':
                ext = 'jpg'
            fname = f"image_{img_counter[0]}.{ext}"
            images.append((fname, b64, image.content_type or 'image/png'))
            return {"src": f"img_{img_counter[0]}"}

        with open(path, 'rb') as _f:
            result = mammoth.convert_to_markdown(
                _f,
                convert_image=mammoth.images.img_element(image_converter)
            )

        md = result.value
        # 去掉 markdown 里的图片引用（图片已通过 images 字段单独发给大模型多模态用）
        md = _re.sub(r'!\[[^\]]*\]\([^)]+\)', '', md)
        # 清理可能产生的空行
        md = _re.sub(r'\n{3,}', '\n\n', md)

        if len(md) > max_chars:
            md = md[:max_chars] + "\n\n...(内容过长已截断)"

        return md, images, None
    except Exception as e:
        return "", [], f"转换 Markdown 失败：{e}"


def read_document_as_markdown(path, max_chars=60000):
    """docx → markdown（图片单独提取），其他格式走 read_document 纯文本。
    返回 (markdown_text, images, error)
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == '.docx':
        return _read_docx_as_markdown(path, max_chars)
    else:
        text, err = read_document(path, max_chars)
        return text, [], err
