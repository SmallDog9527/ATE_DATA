# -*- coding: utf-8 -*-
"""
文档知识库（混合检索 RAG）

把 PDF/文本/docx 切块、建索引、按需检索。ChipAgent问 datasheet/DFT/测试方案时，
先在这里找到最相关的几段，连同问题一起给 AI。

检索策略（双路 + RRF 融合）：
- 关键词路：SQLite FTS5 + BM25（中文按 2/3-gram + 英文分词），精确型号/术语命中稳
- 语义路：fastembed（BAAI/bge-small-zh-v1.5，ONNX CPU，无需 Ollama/GPU），近义/口语化召回好
- 两路结果用 Reciprocal Rank Fusion 融合排序

存储：
- 主索引 SQLite：KB_DIR/kb.db（files / chunks / chunks_fts / vecs 四表）
- INDEX_FILE（KB_DIR/index.json）保留为"最近构建时间"标记，兼容旧调用方的 5 分钟缓存判断

索引架构（多源 + 增量）：
- 全局源 GLOBAL_SOURCES：本地 KB_DIR + NAS（0_Datasheet / AI/ATE_PGM），source='global'
- 项目源：build_index(doc_dir) 以 source=目录名 建索引
- 按 (path,mtime,size) 指纹增量：只有新增/改动的文件才重新切块+嵌入

优雅降级：fastembed 不可用（未装/无法下载）时自动退回纯关键词 BM25，功能不中断。

对外 API 保持向后兼容：search / build_index / build_global_index / format_results /
extract_pdf_text / INDEX_FILE / KB_DIR。新增 kb_status / rebuild_async。
"""
import os
import re
import json
import time
import sqlite3
import threading
import hashlib
from . import KB_DIR, INDEX_FILE, PROJECTS_DIR  # noqa: F401  (向后兼容再导出)

os.makedirs(KB_DIR, exist_ok=True)

DB_FILE = os.path.join(KB_DIR, 'kb.db')
STATUS_FILE = os.path.join(KB_DIR, 'kb_status.json')
SOURCES_FILE = os.path.join(KB_DIR, 'sources.json')

# NAS 全局知识源（可在 sources.json 覆盖）。只读，不改动源文件。
DEFAULT_GLOBAL_SOURCES = [
    KB_DIR,
    *[item for item in os.environ.get('CHIP_KNOWLEDGE_SOURCES', '').split(os.pathsep) if item],
]

_EMBED_MODEL = 'BAAI/bge-small-zh-v1.5'
os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')

# 嵌入器懒加载单例
_embedder = None
_embed_failed = False
_embed_lock = threading.Lock()

# fastembed 模型缓存的永久目录（默认在 %TEMP% 下，会被磁盘清理误删导致语义检索失效）
_EMBED_CACHE_DIR = os.path.join(os.path.dirname(KB_DIR), 'fastembed_cache')


def _get_embedder():
    """懒加载 fastembed 模型；失败则返回 None（降级为纯关键词）。
    local_files_only=True：跳过 HuggingFace 更新检查——公司网下该检查会挂满
    超时（实测 mcp_server 首次 query_knowledge 因此耗 120s）。缓存缺失时回退
    一次允许联网的加载（经 hf-mirror 自动补下载）。"""
    global _embedder, _embed_failed
    if _embedder is not None or _embed_failed:
        return _embedder
    with _embed_lock:
        if _embedder is not None or _embed_failed:
            return _embedder
        try:
            from fastembed import TextEmbedding
            os.makedirs(_EMBED_CACHE_DIR, exist_ok=True)
            threads = max(1, int(os.environ.get('FASTEMBED_THREADS', '2')))
            try:
                _embedder = TextEmbedding(_EMBED_MODEL, cache_dir=_EMBED_CACHE_DIR, threads=threads, local_files_only=True)
            except Exception:
                # Local cache missing -> allow one online download via hf-mirror
                _embedder = TextEmbedding(_EMBED_MODEL, cache_dir=_EMBED_CACHE_DIR, threads=threads)
        except Exception:
            _embedder = None
            _embed_failed = True
    return _embedder


# ── 文本处理 ──────────────────────────────────────────────────

def _normalize(text):
    return re.sub(r'\s+', ' ', text.lower())


def _chunk_text(text, chunk_size=800, overlap=100):
    text = re.sub(r'\s+', ' ', text)
    if len(text) <= chunk_size:
        return [text] if text.strip() else []
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += chunk_size - overlap
    return chunks


def _tokens(text):
    """中文 2/3-gram + 英文数字词，用于 FTS5 关键词检索。"""
    t = _normalize(text)
    toks = re.findall(r'[a-z0-9]+', t)
    for run in re.findall(r'[一-鿿]+', t):
        for n in (2, 3):
            for i in range(len(run) - n + 1):
                toks.append(run[i:i + n])
    return toks


def _seg_for_fts(text):
    """切块文本 → FTS 索引用的分词串（空格分隔）。"""
    return ' '.join(_tokens(text))


# ── 页眉页脚噪声清洗（AccoTEST 手册每页重复装饰，会污染向量检索）──────────

# raw.txt 里 PDF→文本 转换嵌入的页码标记：=== 第 N 页 ===
_PAGE_MARK = re.compile(r'===\s*第\s*(\d+)\s*页\s*===')

# 强噪声特征：手册页眉页脚的固定宣传语，绝不会出现在正文长句里 → 命中即删（不限行长）
_STRONG_NOISE = [
    re.compile(r'Make\s+Testing\s+More\s+Valuable', re.I),
    re.compile(r'AccoTEST\s+BU', re.I),
    re.compile(r'Beijing\s+Huafeng\s+Test', re.I),
    re.compile(r'©\s*\d{4}', re.I),
    re.compile(r'[Aa]ll\s+rights\s+reserved', re.I),
]
# 弱噪声特征：accotest 域名可能夹在正文/示例 URL 中 → 仅整行很短时才删，避免误伤正文
_WEAK_NOISE = [
    re.compile(r'(www|ww)\.?accotest\.com', re.I),
    re.compile(r'accotest\.com', re.I),
]


def _is_noise_line(line):
    """判断单行是否为页眉/页脚/空行等噪声。"""
    s = line.strip()
    if not s:
        return True
    # 纯页码（1~4 位数字独立成行）
    if re.fullmatch(r'\d{1,4}', s):
        return True
    # 纯点线/空白（目录引导点、分隔线）
    if re.fullmatch(r'[\s\u3000.\-—_=*·]+', s):
        return True
    # 强特征：命中即删（PDF 页眉常是一整条超长行，不能限长度）
    for pat in _STRONG_NOISE:
        if pat.search(s):
            return True
    # 弱特征（域名）：仅短行才删，避免误删含 URL 的正文长句
    if len(s) <= 100:
        for pat in _WEAK_NOISE:
            if pat.search(s):
                return True
    return False


def _strip_noise(text):
    """逐行剔除页眉页脚噪声，保留正文。在切块之前按页调用。"""
    kept = [ln for ln in text.splitlines() if not _is_noise_line(ln)]
    return '\n'.join(kept)


def _split_paged_text(raw):
    """把带 === 第 N 页 === 标记的文本按页拆分并清洗。
    返回 [(page, cleaned_text)]；无页码标记时按单页(0)处理。"""
    parts = _PAGE_MARK.split(raw)
    if len(parts) >= 3:
        out = []
        for i in range(1, len(parts), 2):
            try:
                page = int(parts[i])
            except ValueError:
                continue
            body = _strip_noise(parts[i + 1])
            if body.strip():
                out.append((page, body))
        if out:
            return out
    body = _strip_noise(raw)
    return [(0, body)] if body.strip() else []


def extract_pdf_text(pdf_path):
    """用 pymupdf 提取 PDF 全文，返回 [(页码, 文本)]（已清洗页眉页脚）。"""
    try:
        import fitz
    except ImportError:
        return []
    out = []
    try:
        doc = fitz.open(pdf_path)
        for pn in range(len(doc)):
            text = _strip_noise(doc[pn].get_text())
            if text.strip():
                out.append((pn + 1, text))
        doc.close()
    except Exception:
        return []
    return out


# ── DB ────────────────────────────────────────────────────────

def _conn():
    c = sqlite3.connect(DB_FILE, timeout=30)
    c.execute('PRAGMA journal_mode=WAL')
    return c


def _init_db():
    c = _conn()
    c.executescript('''
        CREATE TABLE IF NOT EXISTS files(
            id INTEGER PRIMARY KEY, source TEXT, path TEXT UNIQUE,
            name TEXT, dir TEXT, mtime REAL, size INTEGER);
        CREATE TABLE IF NOT EXISTS chunks(
            id INTEGER PRIMARY KEY, file_id INTEGER, page INTEGER, text TEXT);
        CREATE TABLE IF NOT EXISTS vecs(
            chunk_id INTEGER PRIMARY KEY, blob BLOB);
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(seg);
    ''')
    c.commit()
    c.close()


def _global_sources():
    try:
        if os.path.exists(SOURCES_FILE):
            with open(SOURCES_FILE, 'r', encoding='utf-8') as f:
                lst = json.load(f).get('sources')
                if lst:
                    return [s for s in lst if os.path.isdir(s)]
    except Exception:
        pass
    return [s for s in DEFAULT_GLOBAL_SOURCES if os.path.isdir(s)]


_TEXT_EXT = ('.txt', '.md')
_DOCX_EXT = ('.docx',)


def _iter_docs(doc_dir):
    """遍历目录下受支持文件（跳过索引/隐藏文件）。"""
    for root, _, files in os.walk(doc_dir):
        for fname in files:
            if fname == 'index.json' or fname.endswith('_index.json') or fname.startswith('.'):
                continue
            low = fname.lower()
            if low.endswith('.pdf') or low.endswith(_TEXT_EXT) or low.endswith(_DOCX_EXT):
                yield os.path.join(root, fname)


def _chunks_of_file(fpath):
    """解析一个文件 → [(page, chunk_text)]。"""
    ext = fpath.lower()
    out = []
    try:
        if ext.endswith('.pdf'):
            for page, text in extract_pdf_text(fpath):
                for c in _chunk_text(text):
                    out.append((page, c))
        elif ext.endswith(_TEXT_EXT):
            with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
                for page, body in _split_paged_text(f.read()):
                    for c in _chunk_text(body):
                        out.append((page, c))
        elif ext.endswith(_DOCX_EXT):
            from docx import Document
            doc = Document(fpath)
            text = '\n'.join(p.text for p in doc.paragraphs if p.text.strip())
            for ti, table in enumerate(doc.tables):
                text += f'\n[Table {ti}]\n'
                for row in table.rows:
                    text += ' | '.join(c.text.strip() for c in row.cells) + '\n'
            for c in _chunk_text(text):
                out.append((0, c))
    except Exception:
        return []
    return out


def _embed_texts(texts):
    """Batch embed texts in small slices to keep memory footprint low."""
    emb = _get_embedder()
    if emb is None:
        return None
    import gc
    import numpy as np
    vecs = []
    slice_size = 32
    for start in range(0, len(texts), slice_size):
        batch = texts[start:start + slice_size]
        for v in emb.embed(batch, batch_size=16):
            vecs.append(np.asarray(v, dtype='float32'))
        gc.collect()
    return vecs


def _index_source(c, source, doc_dir, progress=None):
    """把一个目录源增量索引进 DB。返回 (新增/更新文件数, 错误数)。
    注意：known/seen 的清理范围必须限定在 doc_dir 前缀内——多个目录可共用同一
    source（如 NAS 各目录都是 'global'），否则处理后一个目录会把前一个删掉。"""
    cur = c.cursor()
    prefix = os.path.normpath(doc_dir)
    known = {row[0]: (row[1], row[2]) for row in
             cur.execute('SELECT path, mtime, size FROM files WHERE source=?', (source,))
             if os.path.normpath(row[0]).startswith(prefix)}
    seen = set()
    updated = 0
    for fpath in _iter_docs(doc_dir):
        seen.add(fpath)
        try:
            st = os.stat(fpath)
        except Exception:
            continue
        fp = (st.st_mtime, st.st_size)
        if known.get(fpath) == fp:
            continue  # 未变，跳过
        chunks = _chunks_of_file(fpath)
        if not chunks:
            continue
        # 清旧
        old = [r[0] for r in cur.execute(
            'SELECT id FROM chunks WHERE file_id=(SELECT id FROM files WHERE path=?)', (fpath,))]
        if old:
            qm = ','.join('?' * len(old))
            cur.execute(f'DELETE FROM chunks WHERE id IN ({qm})', old)
            cur.execute(f'DELETE FROM chunks_fts WHERE rowid IN ({qm})', old)
            cur.execute(f'DELETE FROM vecs WHERE chunk_id IN ({qm})', old)
        cur.execute('DELETE FROM files WHERE path=?', (fpath,))
        cur.execute('INSERT INTO files(source,path,name,dir,mtime,size) VALUES(?,?,?,?,?,?)',
                    (source, fpath, os.path.basename(fpath),
                     os.path.relpath(os.path.dirname(fpath), doc_dir), st.st_mtime, st.st_size))
        fid = cur.lastrowid
        texts, pages = [], []
        for page, ct in chunks:
            cur.execute('INSERT INTO chunks(file_id,page,text) VALUES(?,?,?)', (fid, page, ct))
            cid = cur.lastrowid
            cur.execute('INSERT INTO chunks_fts(rowid,seg) VALUES(?,?)', (cid, _seg_for_fts(ct)))
            texts.append(ct)
            pages.append(cid)
        vecs = _embed_texts(texts)
        if vecs:
            for cid, v in zip(pages, vecs):
                cur.execute('INSERT INTO vecs(chunk_id,blob) VALUES(?,?)', (cid, v.tobytes()))
        updated += 1
        if progress:
            progress(os.path.basename(fpath))
    # 删除源中已消失的文件（级联清理 chunks/fts/vecs）
    for path in known:
        if path not in seen:
            dead = [r[0] for r in cur.execute(
                'SELECT id FROM chunks WHERE file_id=(SELECT id FROM files WHERE path=?)', (path,))]
            if dead:
                qm = ','.join('?' * len(dead))
                cur.execute(f'DELETE FROM chunks_fts WHERE rowid IN ({qm})', dead)
                cur.execute(f'DELETE FROM vecs WHERE chunk_id IN ({qm})', dead)
                cur.execute(f'DELETE FROM chunks WHERE id IN ({qm})', dead)
            cur.execute('DELETE FROM files WHERE path=?', (path,))
    c.commit()
    return updated, 0


def _rm_source_files(c, source):
    c.execute('DELETE FROM chunks WHERE file_id IN (SELECT id FROM files WHERE source=?)', (source,))
    c.execute('DELETE FROM vecs WHERE chunk_id NOT IN (SELECT id FROM chunks)')
    c.execute('DELETE FROM files WHERE source=?', (source,))
    c.commit()


def build_global_index(force=False, wipe=False):
    """索引所有全局源（本地 KB + NAS）。按 (mtime,size) 指纹增量，force 参数保留兼容
    旧调用方（含义=忽略时间缓存做一次增量扫描，未变文件不会重新嵌入）。
    wipe=True 才清空全库重建（很慢，仅 kb_reindex(force=true) 显式使用）。
    返回 (条目数, 错误列表)。写 INDEX_FILE 标记。"""
    _init_db()
    c = _conn()
    if wipe:
        c.executescript('DELETE FROM vecs; DELETE FROM chunks_fts; DELETE FROM chunks; DELETE FROM files;')
        c.commit()
    errs = []
    n = 0
    for src in _global_sources():
        try:
            cnt, _ = _index_source(c, 'global', src)
            n += cnt
        except Exception as e:
            errs.append(f"{src}: {e}")
    total = c.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
    c.close()
    _write_index_marker({'chunks': total, 'built_at': time.time()})
    return total, errs


def build_index(doc_dir):
    """索引一个项目 docs 目录（source=目录名），增量。返回 (条目数, 错误列表)。"""
    _init_db()
    if not os.path.isdir(doc_dir):
        return 0, [f'目录不存在: {doc_dir}']
    source = os.path.basename(os.path.normpath(doc_dir))
    c = _conn()
    try:
        cnt, errs = _index_source(c, source, doc_dir)
    finally:
        c.close()
    return cnt, errs


def _write_index_marker(meta):
    """写 INDEX_FILE 标记（兼容旧调用方的 mtime 缓存判断）。"""
    try:
        with open(INDEX_FILE, 'w', encoding='utf-8') as f:
            json.dump(meta, f)
    except Exception:
        pass


# ── 检索 ──────────────────────────────────────────────────────

_ID_RE = re.compile(r'^[a-z]+\d[a-z0-9]*$|^\d+[a-z]+\w*$')


def _kw_search(c, query, sources, limit):
    toks = _tokens(query)
    if not toks:
        return []
    uniq = list(dict.fromkeys(toks))[:40]
    esc = ['"%s"' % t.replace('"', '') for t in uniq]
    # 型号类标识符（字母+数字，如 hl8021/sts8200）必须命中，其余词尽力匹配
    ids = [e for e in esc if _ID_RE.match(e.strip('"'))]
    rest = [e for e in esc if e not in ids]
    if ids:
        q = ' AND '.join(ids)
        if rest:
            q += ' AND (' + ' OR '.join(rest) + ')' if len(rest) > 1 else ' AND ' + rest[0]
    elif len(esc) > 1:
        q = ' AND '.join(esc)
    else:
        q = esc[0]
    ph = ','.join('?' * len(sources))

    def _run(query_str):
        try:
            return c.execute(
                f'''SELECT ch.id, bm25(chunks_fts) AS score
                    FROM chunks_fts
                    JOIN chunks ch ON ch.id = chunks_fts.rowid
                    JOIN files f ON f.id = ch.file_id
                    WHERE chunks_fts MATCH ? AND f.source IN ({ph})
                    ORDER BY score LIMIT ?''',
                (query_str, *sources, limit)).fetchall()
        except sqlite3.Error:
            return []

    rows = _run(q)
    if not rows:
        if ids:
            # 型号手册常为英文，中文词 AND 不上 → 回退"仅型号"，语义交给向量路补
            rows = _run(' AND '.join(ids))
        elif len(esc) > 1:
            rows = _run(' OR '.join(esc))
    return [r[0] for r in rows]  # bm25 越小越相关


# bge-zh 检索模型要求查询侧加指令前缀（fastembed 不会自动加，实测验证）
_BGE_QUERY_INSTRUCTION = '为这个句子生成表示以用于检索相关文章：'


def _vec_search(c, query, sources, limit):
    emb = _get_embedder()
    if emb is None:
        return []
    import numpy as np
    qv = np.asarray(list(emb.embed([_BGE_QUERY_INSTRUCTION + query]))[0], dtype='float32')
    qn = qv / (np.linalg.norm(qv) + 1e-9)
    ph = ','.join('?' * len(sources))
    rows = c.execute(
        f'''SELECT ch.id, v.blob FROM chunks ch
            JOIN files f ON f.id = ch.file_id
            JOIN vecs v ON v.chunk_id = ch.id
            WHERE f.source IN ({ph})''', sources).fetchall()
    if not rows:
        return []
    ids = [r[0] for r in rows]
    M = np.stack([np.frombuffer(r[1], dtype='float32') for r in rows])
    M = M / (np.linalg.norm(M, axis=1, keepdims=True) + 1e-9)
    sims = M @ qn
    order = np.argsort(-sims)[:limit]
    return [ids[i] for i in order]


def search(query, top_k=5, proj_doc_dir=None):
    """混合检索（关键词 BM25 + 向量语义，RRF 融合）。返回带来源+页码的片段。"""
    _init_db()
    sources = ['global']
    if proj_doc_dir:
        sources.append(os.path.basename(os.path.normpath(proj_doc_dir)))
    c = _conn()
    try:
        cand = max(20, top_k * 4)
        kw = _kw_search(c, query, sources, cand)
        vec = _vec_search(c, query, sources, cand)
        # RRF 融合
        k = 60
        fused = {}
        for rank, cid in enumerate(kw):
            fused[cid] = fused.get(cid, 0) + 1.0 / (k + rank + 1)
        for rank, cid in enumerate(vec):
            fused[cid] = fused.get(cid, 0) + 1.0 / (k + rank + 1)
        ranked = sorted(fused.items(), key=lambda x: -x[1])[:top_k]
        results = []
        for cid, score in ranked:
            row = c.execute(
                '''SELECT ch.text, ch.page, f.name, f.dir FROM chunks ch
                   JOIN files f ON f.id=ch.file_id WHERE ch.id=?''', (cid,)).fetchone()
            if not row:
                continue
            results.append({
                'file': row[2], 'dir': row[3], 'page': row[1],
                'text': row[0][:500], 'score': round(score, 4),
            })
        return results
    finally:
        c.close()


def format_results(results):
    if not results:
        return ''
    lines = []
    for r in results[:5]:
        loc = f"{r['dir']}/{r['file']}" if r['dir'] else r['file']
        if r['page']:
            loc += f" 第{r['page']}页"
        lines.append(f"[来源: {loc}]\n{r['text']}")
    return '\n\n'.join(lines)


# ── 后台重建 + 状态（供 mcp kb_reindex / kb_status） ────────────

_rebuilding = False


def _set_status(d):
    try:
        with open(STATUS_FILE, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _read_status():
    try:
        with open(STATUS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def kb_status():
    """返回索引状态：文件/块数、是否可语义检索、重建进度。"""
    _init_db()
    c = _conn()
    try:
        nf = c.execute('SELECT COUNT(*) FROM files').fetchone()[0]
        nc = c.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
        nv = c.execute('SELECT COUNT(*) FROM vecs').fetchone()[0]
    finally:
        c.close()
    st = _read_status()
    return {
        'files': nf, 'chunks': nc, 'vectors': nv,
        'semantic_ready': nv > 0 and not _embed_failed,
        'keyword_ready': nc > 0,
        'rebuilding': _rebuilding or st.get('rebuilding', False),
        'last': st,
    }


def rebuild_async(force=False):
    """后台线程重建全局索引（不阻塞调用方）。进度写 kb_status.json。"""
    global _rebuilding
    if _rebuilding:
        return {'started': False, 'message': '已有重建任务在运行'}
    _rebuilding = True
    _set_status({'rebuilding': True, 'started_at': time.time(), 'current': ''})

    def _worker():
        global _rebuilding
        try:
            def prog(name):
                _set_status({'rebuilding': True, 'current': name, 'at': time.time()})
            total, errs = build_global_index(wipe=force)
            _set_status({'rebuilding': False, 'done_at': time.time(),
                         'chunks': total, 'errors': errs[:10]})
        except Exception as e:
            _set_status({'rebuilding': False, 'error': str(e)})
        finally:
            _rebuilding = False

    threading.Thread(target=_worker, daemon=True).start()
    return {'started': True, 'message': '知识库重建已在后台开始，可用 kb_status 查询进度'}


def warmup_async():
    """后台预热嵌入模型（服务启动时调用，避免用户首查付冷启动/网络检查成本）。"""
    def _w():
        try:
            _get_embedder()
        except Exception:
            pass
    threading.Thread(target=_w, daemon=True).start()


if __name__ == '__main__':
    n, errs = build_global_index(force=True)
    print(f'全局索引块数: {n}, 错误: {len(errs)}')
    for x in search('偏置电流是多少', top_k=3):
        print(f"  [{x['file']} p{x['page']}] score={x['score']} {x['text'][:40]}")
