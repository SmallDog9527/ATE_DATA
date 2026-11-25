/**
 * ChipAgent记忆管理插件 — dsh 原生 TypeScript 插件
 *
 * 把ChipAgent原有的 Python 记忆系统（memory.py + projects.py → JSON 文件）
 * 以 dsh 原生工具形式暴露给模型，零进程开销，直接用 node:fs 读写 JSON。
 *
 * 记忆数据位置：
 * - 全局记忆: D:\chip-agent\backend\services\agent\agent_memory.json
 * - 项目记忆: D:\chip-agent\backend\services\agent\projects\<name>\memory.json
 *
 * 工具列表：
 * - get_agent_memory: 读全局记忆
 * - record_chip_query: 记录芯片查询
 * - add_user_preference: 记录用户偏好
 * - add_memory_note: 追加备注/教训
 * - set_project_preference: 记录项目偏好
 * - record_doc_access: 记录文档访问
 * - get_project_memory: 读项目记忆
 * - get_all_project_memories: 读所有项目记忆概要
 * - learn_from_conversation: 让 LLM 总结对话提取偏好
 *
 * @module chipagent-memory
 */

import type { Context } from '@deepseek-ai/cordis'
import { defineTool } from '@deepseek-ai/dsh-tools'
import * as fs from 'node:fs'
import * as path from 'node:path'

export const name = 'chipagent-memory'
export const inject = ['tools', 'systemPrompt']

// ── 路径常量 ──────────────────────────────────────────────────

const BACKEND_DIR = 'D:\\chip-agent\\backend\\services\\agent'
const GLOBAL_MEMORY_FILE = path.join(BACKEND_DIR, 'agent_memory.json')
const PROJECTS_DIR = path.join(BACKEND_DIR, 'projects')

// ── 默认记忆结构 ──────────────────────────────────────────────

interface MemoryData {
  user_prefs: Record<string, string>
  frequent_chips: Record<string, number>
  history: Array<{ chip?: string; ask?: string; ts: string }>
  notes: Array<{ text: string; ts: string }>
  project_prefs: Record<string, string>
  frequent_docs: Record<string, number>
  conversation_summaries: Record<string, string>
}

interface ProjectMemoryData {
  frequent_chips: Record<string, number>
  history: Array<{ chip?: string; ask?: string; ts: string }>
  notes: Array<{ text: string; ts: string }>
  user_prefs: Record<string, string>
  project_prefs: Record<string, string>
}

const DEFAULT_MEMORY: MemoryData = {
  user_prefs: {},
  frequent_chips: {},
  history: [],
  notes: [],
  project_prefs: {},
  frequent_docs: {},
  conversation_summaries: {},
}

const DEFAULT_PROJECT_MEMORY: ProjectMemoryData = {
  frequent_chips: {},
  history: [],
  notes: [],
  user_prefs: {},
  project_prefs: {},
}

// ── JSON 读写工具函数 ─────────────────────────────────────────

function readJson<T>(filePath: string, defaultValue: T): T {
  try {
    if (!fs.existsSync(filePath)) return defaultValue
    const raw = fs.readFileSync(filePath, 'utf-8')
    return { ...defaultValue, ...JSON.parse(raw) } as T
  } catch {
    return defaultValue
  }
}

function writeJson(filePath: string, data: unknown): void {
  try {
    const dir = path.dirname(filePath)
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(filePath, JSON.stringify(data, null, 2), 'utf-8')
  } catch {
    // 静默失败（跟 Python 版行为一致）
  }
}

function nowIso(): string {
  return new Date().toISOString()
}

function topN(obj: Record<string, number>, n: number): Record<string, number> {
  return Object.fromEntries(
    Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, n),
  )
}

function projectMemoryPath(project: string): string {
  return path.join(PROJECTS_DIR, project, 'memory.json')
}

// ── system prompt section ─────────────────────────────────────

const MEMORY_SYSTEM_PROMPT = `## 记忆系统

你拥有持久化记忆，可以通过以下工具读写：

- **get_agent_memory**: 对话开始时调用，获取用户偏好、常用芯片、历史查询、备注教训
- **get_project_memory**: 进入项目对话时调用，获取该项目独立的历史上下文
- **record_chip_query**: 用户提到某个芯片型号时调用，累计常用统计
- **add_user_preference**: 用户明确表达偏好时调用（如"我喜欢表格输出"）
- **add_memory_note**: 记录工作规则或教训（如"数据拉取必须一次拿全"）
- **set_project_preference**: 记录项目级偏好
- **record_doc_access**: 用户查看文档时调用
- **get_all_project_memories**: 未指定项目时调用，浏览所有项目记忆
- **learn_from_conversation**: 对话结束后总结提取偏好

使用原则：
1. 对话开始时调 get_agent_memory 获取上下文
2. 进入项目对话时额外调 get_project_memory
3. 用户提到芯片型号时调 record_chip_query
4. 从对话中学到明确偏好时调 add_user_preference 或 add_memory_note
5. 不要猜测或编造偏好，只记录用户明确表达过的`

// ── 插件入口 ──────────────────────────────────────────────────

export function apply(ctx: Context): void {
  // 注册 system prompt section
  ctx.systemPrompt.section({
    name: 'chipagent:memory',
    order: 50,
    text: MEMORY_SYSTEM_PROMPT,
  })

  // ── 工具: get_agent_memory ──────────────────────────────────

  ctx.tools.register(defineTool({
    name: 'get_agent_memory',
    description:
      '读取ChipAgent全局记忆。返回用户偏好、常用芯片(含次数)、最近查询历史、用户备注/教训、项目偏好、常用文档。'
      + '在对话开始时调用此工具获取记忆上下文，了解用户的工作习惯和历史。',
    parameters: {},
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
    },
    execute(): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      const result = {
        user_prefs: mem.user_prefs,
        frequent_chips: topN(mem.frequent_chips, 10),
        recent_history: (mem.history || []).slice(-5),
        notes: (mem.notes || []).slice(-10),
        project_prefs: mem.project_prefs,
        frequent_docs: topN(mem.frequent_docs || {}, 10),
      }
      return Promise.resolve(result)
    },
  }))

  // ── 工具: record_chip_query ─────────────────────────────────

  ctx.tools.register(defineTool({
    name: 'record_chip_query',
    description:
      "记录一次芯片查询（用户问某个芯片时自动调用）。chip=芯片型号，如 'HL850L'、'IP601'。"
      + '多次查询同一芯片会累计次数，用于统计用户常用芯片。',
    parameters: {
      chip: { type: 'string', required: true, description: "芯片型号，如 'HL850L'" },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { chip: string }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      mem.frequent_chips[args.chip] = (mem.frequent_chips[args.chip] || 0) + 1
      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true, chip: args.chip })
    },
  }))

  // ── 工具: add_user_preference ───────────────────────────────

  ctx.tools.register(defineTool({
    name: 'add_user_preference',
    description:
      '记录一条用户偏好（从对话中学到的）。key=偏好类型(如 report_format, language, work_style)，'
      + 'value=偏好内容。只记录用户明确表达过的偏好，不要猜测。',
    parameters: {
      key: { type: 'string', required: true, description: "偏好类型，如 'report_format'" },
      value: { type: 'string', required: true, description: '偏好内容' },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { key: string; value: string }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      mem.user_prefs[args.key] = args.value
      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true, key: args.key, value: args.value })
    },
  }))

  // ── 工具: add_memory_note ───────────────────────────────────

  ctx.tools.register(defineTool({
    name: 'add_memory_note',
    description:
      '追加一条用户备注或工作教训到记忆。note=要记住的内容(如 "用户要求数据拉取必须一次拿全")。'
      + '最多保留30条，超出自动淘汰最早的。',
    parameters: {
      note: { type: 'string', required: true, description: '要记住的内容' },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { note: string }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      mem.notes.push({ text: args.note, ts: nowIso() })
      mem.notes = mem.notes.slice(-30)
      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true, note: args.note })
    },
  }))

  // ── 工具: set_project_preference ───────────────────────────

  ctx.tools.register(defineTool({
    name: 'set_project_preference',
    description: '记录项目偏好。project=项目名，pref=偏好内容(如 "优先用表格输出良率")。',
    parameters: {
      project: { type: 'string', required: true, description: '项目名' },
      pref: { type: 'string', required: true, description: '偏好内容' },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { project: string; pref: string }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      mem.project_prefs[args.project] = args.pref
      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true })
    },
  }))

  // ── 工具: record_doc_access ────────────────────────────────

  ctx.tools.register(defineTool({
    name: 'record_doc_access',
    description: '记录一次文档访问（用户查看某个文档时调用）。doc_name=文档名。累计访问次数，用于统计常用文档。',
    parameters: {
      doc_name: { type: 'string', required: true, description: '文档名' },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { doc_name: string }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      if (!mem.frequent_docs) mem.frequent_docs = {}
      mem.frequent_docs[args.doc_name] = (mem.frequent_docs[args.doc_name] || 0) + 1
      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true })
    },
  }))

  // ── 工具: get_project_memory ────────────────────────────────

  ctx.tools.register(defineTool({
    name: 'get_project_memory',
    description:
      '读取项目专属记忆。返回该项目独立的用户偏好、常用芯片、查询历史、备注、项目偏好。'
      + '进入某个项目对话时调用，获取该项目的历史上下文。',
    parameters: {
      project: { type: 'string', required: true, description: '项目名' },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
    },
    execute(args: { project: string }): Promise<unknown> {
      const mem = readJson<ProjectMemoryData>(projectMemoryPath(args.project), DEFAULT_PROJECT_MEMORY)
      const result = {
        project: args.project,
        user_prefs: mem.user_prefs,
        frequent_chips: topN(mem.frequent_chips, 10),
        history: (mem.history || []).slice(-10),
        notes: (mem.notes || []).slice(-10),
        project_prefs: mem.project_prefs,
      }
      return Promise.resolve(result)
    },
  }))

  // ── 工具: get_all_project_memories ──────────────────────────

  ctx.tools.register(defineTool({
    name: 'get_all_project_memories',
    description: '读取所有项目的记忆概要。未指定具体项目对话时调用，了解用户所有项目的历史上下文。',
    parameters: {},
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
    },
    execute(): Promise<unknown> {
      const result: Record<string, unknown> = {}
      try {
        if (fs.existsSync(PROJECTS_DIR)) {
          for (const name of fs.readdirSync(PROJECTS_DIR)) {
            const dirPath = path.join(PROJECTS_DIR, name)
            if (fs.statSync(dirPath).isDirectory() && !name.startsWith('.')) {
              const mem = readJson<ProjectMemoryData>(projectMemoryPath(name), DEFAULT_PROJECT_MEMORY)
              result[name] = {
                frequent_chips: topN(mem.frequent_chips, 5),
                user_prefs: mem.user_prefs,
                notes_count: (mem.notes || []).length,
              }
            }
          }
        }
      } catch {
        // 目录不存在或读取失败，返回空
      }
      return Promise.resolve(result)
    },
  }))

  // ── 工具: learn_from_conversation ────────────────────────────
  // 这个工具让模型自己总结对话、提取偏好，无需外部 LLM 调用

  ctx.tools.register(defineTool({
    name: 'learn_from_conversation',
    description:
      '在一段有意义的对话结束后调用此工具，总结并记录从对话中学到的内容。'
      + '传入你从对话中提取的偏好和教训，工具会自动写入记忆。'
      + '注意：只记录用户明确表达过的偏好，不要猜测或编造。',
    parameters: {
      preferences: {
        type: 'json',
        description: '从对话中提取的用户偏好，JSON对象，如 {"report_format":"表格","language":"中文"}',
      },
      notes: {
        type: 'json',
        description: '从对话中提取的工作规则或教训，JSON数组，如 ["数据拉取必须一次拿全"]',
      },
    },
    output: {
      schema: { type: 'json' },
      render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
    },
    execute(args: { preferences?: Record<string, string>; notes?: string[] }): Promise<unknown> {
      const mem = readJson<MemoryData>(GLOBAL_MEMORY_FILE, DEFAULT_MEMORY)
      let added = { prefs: 0, notes: 0 }

      if (args.preferences && typeof args.preferences === 'object') {
        for (const [key, value] of Object.entries(args.preferences)) {
          mem.user_prefs[key] = value
          added.prefs++
        }
      }

      if (args.notes && Array.isArray(args.notes)) {
        for (const note of args.notes) {
          mem.notes.push({ text: note, ts: nowIso() })
          added.notes++
        }
        mem.notes = mem.notes.slice(-30)
      }

      writeJson(GLOBAL_MEMORY_FILE, mem)
      return Promise.resolve({ ok: true, ...added })
    },
  }))
}
