"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.Collector = void 0;
/**
 * collector.ts — 自进化采集核心
 *
 * 扫描 dsh 会话日志（sessions/<cwd>/<id>/session.jsonl），增量提取三类数据：
 *   1. 操作统计：按 turn 分组 tool/call 工具序列 → operation_stats（连续重复工具折叠）
 *   2. 用户教训：user/message 命中纠正关键词 → lessons（wrong=最近 assistant 文本）
 *   3. 技能使用：tool/call name=="skill" 且加载的是"自动-"技能 → skill_state 使用计数
 * 同一操作模式出现 >= autoSkillThreshold 次 → 自动生成技能文件到 dsh 技能目录。
 *
 * 数据落盘（CHIP_HOME/data/evolution/）：
 *   - evolution.json      lessons + operation_stats（backend /api/agent/evolution 读）
 *   - collector_state.json 每文件 last_seq（增量幂等：只推进到最后一个完整 turn/end）
 *   - skill_state.json    curator 兼容格式（backend curator.py 读，含 last_curate_at）
 *
 * 幂等性设计：last_seq 只推进到「最后一个完整 turn/end 的 seq」，未结算的尾部 turn
 * 留给下次扫描——扫描在 turn 中途被打断也不会丢事件；重复扫描同一区间不产生重复计数。
 */
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const crypto = __importStar(require("crypto"));
/**
 * 把会话原文压成单行，并中和会破坏 YAML frontmatter 的片段。
 *
 * 自动技能的 frontmatter 里会写入「典型场景」（来自会话原文，保留换行）与工具链，
 * 一段带换行或 `---` 的文本就足以撑破 YAML 结构，导致技能加载失败，
 * 或把异常内容当作指令带进后续上下文。
 */
function oneLine(s, max = 150) {
    return String(s == null ? '' : s)
        .replace(/[\r\n]+/g, ' ') // 换行会撑破 frontmatter
        .replace(/-{3,}/g, '—') // YAML 文档分隔符
        .replace(/^[\s\-*#>|]+/, '') // 行首的 YAML 结构字符
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, max);
}
// 纠正关键词（比旧内置 agent 收紧：去掉"不要/不是/不需要/应该是"等高误报词）
const CORRECTION_KEYWORDS = [
    '不对', '错了', '不是这样', '搞错了', '反了', '怎么又',
    '说了几次', '跟你说', '我说的不是', '你理解错了', '理解错了',
    '还是不对', '还是不行', '又错了', '重新做', '重做',
];
const LESSONS_CAP = 20;
const STATS_CAP = 50;
const AUTO_SKILL_PREFIX = '自动-';
function nowStr() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
/** 事件毫秒时间戳 → 本地 '%Y-%m-%d %H:%M'（无效时回退当前时间） */
function fmtTime(ms) {
    if (typeof ms !== 'number' || !Number.isFinite(ms) || ms <= 0)
        return nowStr();
    const d = new Date(ms);
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
/** 用户消息是否为系统注入/子代理指派（这类内容不做教训检测） */
function isInjectedText(text) {
    return (text.startsWith('You are') ||
        text.startsWith('<system-reminder') ||
        text.startsWith('<memos_context') ||
        text.includes('<task-notification') ||
        text.includes('system-reminder') ||
        text.includes('<memos_context') ||
        text.includes('UNTRUSTED DATA') ||
        text.includes('automatically generated checkpoint') ||
        text.includes('checkpoint condensing') ||
        text.startsWith('<command-'));
}
class Collector {
    cfg;
    scanning = false;
    constructor(cfg) {
        this.cfg = cfg;
    }
    // ---------- 存储读写（原子写：tmp + rename） ----------
    readJson(file, fallback) {
        try {
            return JSON.parse(fs.readFileSync(file, 'utf8'));
        }
        catch {
            return fallback;
        }
    }
    atomicWriteJson(file, data) {
        fs.mkdirSync(path.dirname(file), { recursive: true });
        const tmp = file + '.tmp';
        fs.writeFileSync(tmp, JSON.stringify(data, null, 2), 'utf8');
        fs.renameSync(tmp, file);
    }
    loadEvolution() {
        return this.readJson(path.join(this.cfg.dataDir, 'evolution.json'), {
            lessons: [],
            operation_stats: {},
            op_scenes: {},
            generated_skills: {},
            last_scan: null,
            total_scans: 0,
        });
    }
    saveEvolution(d) {
        this.atomicWriteJson(path.join(this.cfg.dataDir, 'evolution.json'), d);
    }
    loadState() {
        return this.readJson(path.join(this.cfg.dataDir, 'collector_state.json'), {
            files: {},
        });
    }
    saveState(s) {
        this.atomicWriteJson(path.join(this.cfg.dataDir, 'collector_state.json'), s);
    }
    loadSkillState() {
        return this.readJson(path.join(this.cfg.dataDir, 'skill_state.json'), {
            skills: {},
            last_curate_at: null,
        });
    }
    saveSkillState(s) {
        this.atomicWriteJson(path.join(this.cfg.dataDir, 'skill_state.json'), s);
    }
    /** 记录一次自动技能使用（dsh 加载"自动-"技能时） */
    touchSkill(name, skillState) {
        const now = nowStr();
        const entry = skillState.skills[name] || {
            state: 'active',
            use_count: 0,
            first_used: null,
            last_used: null,
        };
        entry.use_count += 1;
        entry.last_used = now;
        if (!entry.first_used)
            entry.first_used = now;
        entry.state = 'active';
        skillState.skills[name] = entry;
    }
    // ---------- 主入口 ----------
    async scanOnce() {
        const started = Date.now();
        const result = {
            files_scanned: 0,
            events_new: 0,
            turns_settled: 0,
            lessons_new: 0,
            ops_updated: 0,
            skill_uses: 0,
            skills_created: [],
            duration_ms: 0,
        };
        if (this.scanning) {
            result.error = '上一轮扫描尚未结束，跳过本次';
            return result;
        }
        this.scanning = true;
        try {
            const files = this.listSessionFiles();
            const state = this.loadState();
            const evolution = this.loadEvolution();
            const skillState = this.loadSkillState();
            for (const file of files) {
                const prev = state.files[file] || { last_seq: 0 };
                const r = this.scanFile(file, prev.last_seq);
                state.files[file] = { last_seq: Math.max(prev.last_seq, r.last_seq) };
                result.files_scanned++;
                result.events_new += r.events;
                result.turns_settled += r.turns;
                result.ops_updated += r.ops.size;
                result.skill_uses += r.skillUses;
                // 合并操作统计
                for (const [opKey, r1] of r.ops) {
                    const entry = evolution.operation_stats[opKey] || { count: 0, last_ts: '' };
                    entry.count += r1.count;
                    if (r1.last_ts > entry.last_ts)
                        entry.last_ts = r1.last_ts;
                    evolution.operation_stats[opKey] = entry;
                    if (r.scenes[opKey])
                        evolution.op_scenes[opKey] = r.scenes[opKey];
                }
                // 合并教训（correct 完全相同视为重复）
                for (const lesson of r.lessons) {
                    if (!evolution.lessons.some((l) => l.correct === lesson.correct)) {
                        evolution.lessons.push(lesson);
                        result.lessons_new++;
                    }
                }
                // 合并技能使用
                for (const name of r.skillTouched)
                    this.touchSkill(name, skillState);
            }
            // stats cap：只保留最近 50 种
            const statKeys = Object.keys(evolution.operation_stats);
            if (statKeys.length > STATS_CAP) {
                const kept = statKeys
                    .sort((a, b) => (evolution.operation_stats[b].last_ts || '').localeCompare(evolution.operation_stats[a].last_ts || ''))
                    .slice(0, STATS_CAP);
                const next = {};
                for (const k of kept)
                    next[k] = evolution.operation_stats[k];
                evolution.operation_stats = next;
                const sceneKeys = Object.keys(evolution.op_scenes);
                for (const k of sceneKeys)
                    if (!next[k])
                        delete evolution.op_scenes[k];
            }
            if (evolution.lessons.length > LESSONS_CAP) {
                evolution.lessons = evolution.lessons.slice(-LESSONS_CAP);
            }
            // 自动技能生成（阈值判定在合并之后，跨文件累计）
            for (const [opKey, stat] of Object.entries(evolution.operation_stats)) {
                if (stat.count < this.cfg.autoSkillThreshold)
                    continue;
                if (evolution.generated_skills[opKey])
                    continue;
                const tools = opKey.split('→');
                if (tools.length < 2)
                    continue;
                const created = this.createAutoSkill(opKey, tools, stat, evolution.op_scenes[opKey] || '');
                if (created) {
                    evolution.generated_skills[opKey] = created;
                    result.skills_created.push(created);
                    this.touchSkill(created, skillState);
                    const s = skillState.skills[created];
                    if (s && !s.created_at)
                        s.created_at = nowStr();
                }
            }
            evolution.last_scan = nowStr();
            evolution.total_scans += 1;
            this.saveEvolution(evolution);
            this.saveState(state);
            this.saveSkillState(skillState);
        }
        catch (e) {
            result.error = String(e?.message || e);
            this.cfg.logger?.error?.('EvolutionSource: 扫描失败:', e);
        }
        finally {
            this.scanning = false;
        }
        result.duration_ms = Date.now() - started;
        return result;
    }
    listSessionFiles() {
        const root = this.cfg.sessionRoot;
        const out = [];
        let dirs = [];
        try {
            dirs = fs.readdirSync(root);
        }
        catch {
            return out;
        }
        for (const d of dirs) {
            let subs = [];
            try {
                subs = fs.readdirSync(path.join(root, d));
            }
            catch {
                continue;
            }
            for (const s of subs) {
                // 2026-10-19 修复：引擎实际写 session.v3.jsonl，两个名字都探
                for (const name of ['session.jsonl', 'session.v3.jsonl']) {
                const f = path.join(root, d, s, name);
                try {
                    if (fs.statSync(f).isFile())
                        out.push(f);
                }
                catch {
                    /* not a file */
                }
                }
            }
        }
        return out;
    }
    // ---------- 单文件扫描 ----------
    scanFile(file, fromSeq) {
        const acc = {
            last_seq: fromSeq,
            events: 0,
            turns: 0,
            ops: new Map(),
            scenes: {},
            lessons: [],
            skillUses: 0,
            skillTouched: [],
        };
        let content;
        try {
            content = fs.readFileSync(file, 'utf8');
        }
        catch {
            return acc;
        }
        let isSubagent = false;
        let lastAssistantText = '';
        let lastUserText = '';
        const turnTools = new Map();
        let lastTurnEndSeq = fromSeq;
        for (const line of content.split('\n')) {
            if (!line || line.charCodeAt(0) !== 0x7b /* { */)
                continue;
            // 行级预过滤：type 字段固定在行首附近，避免对海量 chunk 行做完整 JSON.parse
            const tm = /"type":"([^"]+)"/.exec(line.slice(0, 64));
            if (!tm)
                continue;
            const type = tm[1];
            const interesting = type === 'session' ||
                type === 'tool/call' ||
                type === 'turn/end' ||
                type === 'user/message' ||
                type === 'assistant/message';
            if (!interesting)
                continue;
            let ev;
            try {
                ev = JSON.parse(line);
            }
            catch {
                continue;
            }
            const seq = typeof ev.seq === 'number' ? ev.seq : -1;
            if (seq >= 0 && seq <= fromSeq)
                continue; // 增量：跳过已处理区间
            if (seq > acc.last_seq)
                acc.events++;
            switch (type) {
                case 'session': {
                    isSubagent = !!(ev.parentSession || ev.origin === 'subagent');
                    break;
                }
                case 'tool/call': {
                    const d = ev.data || {};
                    const name = String(d.name || '');
                    if (!name)
                        break;
                    let args = d.arguments;
                    if (typeof args === 'string') {
                        try {
                            args = JSON.parse(args);
                        }
                        catch {
                            args = {};
                        }
                    }
                    if (name === 'skill') {
                        const skillName = String(args && args.name ? args.name : '');
                        if (skillName.startsWith(AUTO_SKILL_PREFIX)) {
                            acc.skillUses++;
                            if (!acc.skillTouched.includes(skillName))
                                acc.skillTouched.push(skillName);
                        }
                    }
                    else {
                        const turn = typeof d.turn === 'number' ? d.turn : -1;
                        if (turn >= 0) {
                            let arr = turnTools.get(turn);
                            if (!arr) {
                                arr = [];
                                turnTools.set(turn, arr);
                            }
                            if (arr[arr.length - 1] !== name)
                                arr.push(name); // 连续重复折叠
                        }
                    }
                    break;
                }
                case 'turn/end': {
                    const turn = ev.data && typeof ev.data.turn === 'number' ? ev.data.turn : -1;
                    const tools = turn >= 0 ? turnTools.get(turn) : undefined;
                    if (tools && tools.length >= 2) {
                        const opKey = tools.join('→');
                        if (opKey.length > 5) {
                            const prev = acc.ops.get(opKey);
                            if (prev)
                                prev.count += 1;
                            else
                                acc.ops.set(opKey, { count: 1, last_ts: fmtTime(ev.time) });
                            if (lastUserText)
                                acc.scenes[opKey] = lastUserText.slice(0, 150);
                        }
                    }
                    if (turn >= 0)
                        turnTools.delete(turn);
                    acc.turns++;
                    if (seq > lastTurnEndSeq)
                        lastTurnEndSeq = seq; // 只推进到完整 turn 边界
                    break;
                }
                case 'user/message': {
                    const parts = ((ev.data && ev.data.content) || [])
                        .filter((c) => c && c.type === 'text' && typeof c.text === 'string')
                        .map((c) => c.text);
                    const text = parts.join('\n').trim();
                    if (!text)
                        break;
                    lastUserText = isInjectedText(text) ? '' : text;
                    if (isSubagent || isInjectedText(text) || !lastAssistantText)
                        break;
                    const hit = CORRECTION_KEYWORDS.some((kw) => text.includes(kw));
                    if (hit) {
                        acc.lessons.push({
                            wrong: lastAssistantText.slice(0, 200),
                            correct: text.slice(0, 200),
                            ts: fmtTime(ev.time),
                        });
                    }
                    break;
                }
                case 'assistant/message': {
                    const parts = (((ev.data || {}).message || {}).content || [])
                        .filter((c) => c && c.type === 'text' && typeof c.text === 'string')
                        .map((c) => c.text);
                    const text = parts.join('\n').trim();
                    if (text)
                        lastAssistantText = text;
                    break;
                }
            }
        }
        acc.last_seq = Math.max(fromSeq, lastTurnEndSeq);
        return acc;
    }
    // ---------- 自动技能生成 ----------
    createAutoSkill(opKey, tools, stat, scene) {
        try {
            const hash = crypto.createHash('md5').update(opKey).digest('hex').slice(0, 6);
            const slug = (tools.join('-').replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 40) || 'ops') + '-' + hash;
            const name = AUTO_SKILL_PREFIX + slug;
            const file = path.join(this.cfg.skillsDir, name + '.md');
            // 文件存在保护：状态文件丢失但技能还在，避免重复生成
            if (fs.existsSync(file))
                return name;
            // 工具链与场景都会写进 YAML frontmatter，必须先单行化并中和 `---`
            const chain = oneLine(tools.join(' → '), 120);
            const safeScene = oneLine(scene, 150);
            const sceneLine = safeScene ? `\n> 典型场景：${safeScene}\n` : '';
            const body = `---
name: ${name}
description: 自动生成技能：操作模式「${chain}」已重复出现 ${stat.count} 次
whenToUse: "当任务需要按「${chain}」这类工具序列完成操作时加载，参考历史成功模式，避免重复摸索"
---

# 自动技能：${chain}

## 什么时候用
任务需要按「${chain}」的工具序列完成操作时。此技能由自进化插件从会话日志中自动提炼：
同一操作模式已被成功重复执行 ${stat.count} 次（最近一次 ${stat.last_ts}）。
${sceneLine}
## 操作步骤
1. 明确目标与输入材料（参考下方典型场景）。
2. 按顺序执行各步骤：${tools.map((t, i) => `第 ${i + 1} 步用 \`${t}\``).join('；')}。
3. 每步完成后核对产物是否符合下一步的输入要求。

## 注意事项
- 本技能由日志统计自动生成，步骤是「频率最高」而非「唯一正确」的路径，可按实际情况调整。
- 若某一步多次失败，优先检查输入材料与路径，再考虑换用其他工具。

## 历史记录
- 生成时间：${nowStr()}
- 累计出现：${stat.count} 次
- 最近出现：${stat.last_ts}

## 来源
由 ChipAgent 自进化插件（evolution-source）从 dsh 会话日志自动生成。
`;
            fs.mkdirSync(this.cfg.skillsDir, { recursive: true });
            const tmp = file + '.tmp';
            fs.writeFileSync(tmp, body, 'utf8');
            fs.renameSync(tmp, file);
            this.cfg.logger?.info?.(`EvolutionSource: 自动生成技能 ${name}（模式出现 ${stat.count} 次）`);
            return name;
        }
        catch (e) {
            this.cfg.logger?.warn?.('EvolutionSource: 技能生成失败:', e);
            return null;
        }
    }
}
exports.Collector = Collector;
