from . import SKILLS_DIR
# -*- coding: utf-8 -*-
"""
skill 系统（能力包）— 按需加载版

每个 skill 是一个 .md 文件，放在 gui/skills/ 目录。文件名即 skill 名。
每个 skill 文件第 3-5 行有"什么时候用"和"关键词"标注。

加载策略（渐进式加载）：
  - 不再全量注入所有 skill 到 system prompt
  - 根据用户问题匹配 skill 的关键词，只注入相关的（top_k 个）
  - 如果一个都没匹配到，返回空列表（不注入任何 skill）
  - 同时提供 load_skill 工具，让 AI 在对话中主动按需加载更多 skill

借鉴 AGENTS.md 分层文档思路：
  - skills 目录 = docs/ 目录
  - 每个 skill 文件 = 分层文档
  - detect_skills = 按需加载
"""
import os
import re

# SKILLS_DIR imported from package


def list_skills():
    """列出所有可用 skill 名"""
    if not os.path.isdir(SKILLS_DIR):
        return []
    return [f[:-3] for f in os.listdir(SKILLS_DIR)
            if f.endswith('.md') and not f.startswith('_')]


def load_skill(name):
    """加载 skill 内容，返回字符串或 None"""
    name = name.replace('/', '').replace('\\', '')
    path = os.path.join(SKILLS_DIR, f'{name}.md')
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return f.read().strip()
        except Exception:
            return None
    return None


def _extract_keywords(skill_name):
    """从 skill 文件中提取关键词
    两种来源：
    1. "关键词：xxx、yyy" 显式标注
    2. "什么时候用" 描述行中的实义词
    返回关键词列表，如果没有标注则用 skill 名本身拆词
    """
    content = load_skill(skill_name)
    if not content:
        return []

    keywords = []
    lines = content.split('\n')

    for i, line in enumerate(lines[:12]):
        # 1. 匹配 "关键词：xxx、yyy、zzz"
        m = re.search(r'关键词[：:]\s*(.+)', line)
        if m:
            parts = re.split(r'[、,，；;]', m.group(1))
            for p in parts:
                p = p.strip()
                if p and len(p) >= 2:
                    keywords.append(p)

        # 2. 从"什么时候用"行提取实义词
        #    "## 什么时候用" 可能单独一行，描述在下一行
        if '什么时候用' in line:
            # 找下一行非空行作为描述
            desc = ''
            for j in range(i + 1, min(i + 3, len(lines))):
                next_line = lines[j].strip()
                if next_line and not next_line.startswith('#'):
                    desc = next_line
                    break
            # 也在当前行找 (有些 skill 写在同一行)
            if not desc:
                m2 = re.search(r'什么时候用[：:]*\s*(.+)', line)
                if m2:
                    desc = m2.group(1)

            if desc:
                # 英文单词 (2字符+)
                en_words = re.findall(r'[A-Za-z]{2,}', desc)
                keywords.extend(en_words)
                # 中文: 提取2-4字词组
                cn_runs = re.findall(r'[\u4e00-\u9fff]{2,4}', desc)
                keywords.extend(cn_runs)

    # 3. 如果没有关键词，用 skill 名本身
    if not keywords:
        # 把 skill 名拆成词
        name_words = re.findall(r'[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}', skill_name)
        keywords.extend(name_words)

    return list(set(keywords))


def detect_skills(text, top_k=3, min_score=1):
    """根据用户问题文本，匹配最相关的 skill（按需加载）

    策略：
    1. 提取每个 skill 的关键词
    2. 用户问题中匹配到关键词则加分
    3. 按分数排序，返回 top_k 个
    4. 一个都没匹配到则返回空列表

    参数：
      text: 用户问题文本
      top_k: 最多返回几个 skill（默认3）
      min_score: 最低匹配分（默认1）

    返回：skill 名列表
    """
    if not text:
        return []

    text_lower = text.lower()
    all_skills = list_skills()
    if not all_skills:
        return []

    scored = []
    for skill_name in all_skills:
        keywords = _extract_keywords(skill_name)
        if not keywords:
            continue

        score = 0
        matched = []
        for kw in keywords:
            kw_lower = kw.lower()
            # 精确匹配: 关键词完整出现在文本中
            if kw_lower in text_lower:
                score += max(1, len(kw) // 2)
                matched.append(kw)
            else:
                # 模糊匹配: 关键词的前3字子串（要求关键词>=4字，降低误触发）
                # 例："良率分析"→"良率分"，"测试"这种2字词不走模糊匹配
                if len(kw) >= 4:
                    prefix = kw_lower[:3]
                    if prefix in text_lower:
                        score += 1
                        matched.append(f'{prefix}~')

        if score >= min_score:
            scored.append((score, skill_name, matched))

    # 按分数降序
    scored.sort(key=lambda x: -x[0])

    # 返回 top_k 个 skill 名
    result = [s[1] for s in scored[:top_k]]
    
    # Curator：记录技能使用（供生命周期管理）
    if result:
        try:
            from .curator import record_skill_usage
            for name in result:
                record_skill_usage(name)
        except Exception:
            pass
    
    return result


def detect_skills_with_summary(text, top_k=3, min_score=1):
    """同 detect_skills，但返回 (skill名列表, 匹配信息) 供调试/审计"""
    if not text:
        return [], []

    text_lower = text.lower()
    all_skills = list_skills()
    if not all_skills:
        return [], []

    scored = []
    for skill_name in all_skills:
        keywords = _extract_keywords(skill_name)
        if not keywords:
            continue

        score = 0
        matched = []
        for kw in keywords:
            kw_lower = kw.lower()
            # 精确匹配
            if kw_lower in text_lower:
                score += max(1, len(kw) // 2)
                matched.append(kw)
            else:
                # 模糊匹配: 前3字子串（要求关键词>=4字）
                if len(kw) >= 4:
                    prefix = kw_lower[:3]
                    if prefix in text_lower:
                        score += 1
                        matched.append(f'{prefix}~')

        if score >= min_score:
            scored.append((score, skill_name, matched))

    scored.sort(key=lambda x: -x[0])
    skills = [s[1] for s in scored[:top_k]]
    info = [f"{s[1]} (匹配: {', '.join(s[2])})" for s in scored[:top_k]]
    return skills, info


def generate_skill_catalog():
    """生成技能目录摘要（轻量，适合每次对话注入 system prompt）

    返回格式：
    【可用技能，需要时用 load_skill_content 工具加载完整内容】
    - 技能名 — 一句话描述
    ...
    """
    all_skills = list_skills()
    if not all_skills:
        return ""
    lines = ["【可用技能，需要时用 load_skill_content 工具加载完整内容】"]
    for name in sorted(all_skills):
        desc = _extract_one_line_desc(name)
        if desc:
            lines.append(f"- {name} — {desc}")
    return "\n".join(lines)


def _extract_one_line_desc(skill_name):
    """从 skill 文件中提取一行描述（什么时候用行的内容）"""
    content = load_skill(skill_name)
    if not content:
        return ""
    lines = content.split('\n')
    for i, line in enumerate(lines[:15]):
        if '什么时候用' in line:
            # 下一行非空、非标题行
            for j in range(i + 1, min(i + 3, len(lines))):
                nl = lines[j].strip()
                if nl and not nl.startswith('#') and '关键词' not in nl and nl != '---':
                    return nl[:80]
            # 同一行
            m = re.search(r'什么时候用[：:]*\s*(.+)', line)
            if m:
                return m.group(1)[:80]
        # 兼容 YAML frontmatter: "trigger: xxx"
        if line.strip().startswith('trigger:'):
            m = re.search(r'trigger[：:]\s*(.+)', line)
            if m:
                return m.group(1)[:80]
    # 回退：取前几行非空非标题行
    for line in lines[:5]:
        s = line.strip()
        if s and not s.startswith('#') and '关键词' not in s and s != '---':
            return s[:80]
    return ""


def ensure_skills_dir():
    os.makedirs(SKILLS_DIR, exist_ok=True)


def create_auto_skill(name, content):
    """自动创建技能文件（自进化用）。name 不含 .md 后缀。
    自动加上'自动-'前缀和标准格式。返回 (success, path_or_error)。"""
    try:
        ensure_skills_dir()
        # 安全：禁止路径穿越
        safe_name = name.replace('/', '').replace('\\', '').replace('..', '').strip()
        if not safe_name:
            return False, "技能名不能为空"
        filename = f"自动-{safe_name}.md"
        path = os.path.join(SKILLS_DIR, filename)
        # 如果已存在，不覆盖（说明之前已创建过）
        if os.path.exists(path):
            return True, path
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        return True, path
    except Exception as e:
        return False, str(e)


def cleanup_old_scripts(scripts_dir, max_age_days=7, max_count=100):
    """清理旧的 run_python 脚本。超过 max_age_days 天或超过 max_count 个的删掉。"""
    try:
        if not os.path.isdir(scripts_dir):
            return 0
        import time
        now = time.time()
        files = []
        for f in os.scandir(scripts_dir):
            if f.name.startswith('_run_py_') and f.name.endswith('.py'):
                files.append((f.path, f.stat().st_mtime))
        if not files:
            return 0
        # 按时间降序
        files.sort(key=lambda x: -x[1])
        removed = 0
        for i, (path, mtime) in enumerate(files):
            age_days = (now - mtime) / 86400
            if age_days > max_age_days or i >= max_count:
                try:
                    os.remove(path)
                    removed += 1
                except Exception:
                    pass
        return removed
    except Exception:
        return 0


if __name__ == '__main__':
    ensure_skills_dir()
    print("skills 目录:", SKILLS_DIR)
    print("已加载 skill:", list_skills())

    # 测试按需匹配
    test_cases = [
        "帮我查IP601的良率",
        "给HL850L写个ATE测试程序",
        "生成Excel报表",
        "你好",
        "用Python画个图",
    ]
    print("\n=== 按需匹配测试 ===")
    for t in test_cases:
        skills, info = detect_skills_with_summary(t)
        print(f"\n问题: {t}")
        if skills:
            for s in info:
                print(f"  → {s}")
        else:
            print("  → (无匹配)")
