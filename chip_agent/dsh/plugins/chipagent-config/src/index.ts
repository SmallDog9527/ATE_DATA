/**
 * ChipAgent配置管理插件 — dsh 原生 TypeScript 插件
 *
 * 注册两个 settings namespace：
 *
 * 1. `chipagent-config`：ChipAgent自定义配置（前端设置页 Agent 设置 Tab 读写）
 *    - system_prompt / compress_threshold / agent_name / temperature / model_params
 *    - 持久化到 chipagent-config.json
 *
 * @module chipagent-config
 */

import type { Context } from '@deepseek-ai/cordis'
import type { SettingsNamespace } from '@deepseek-ai/dsh-settings'
import z from '@deepseek-ai/schemastery'
import * as fs from 'node:fs'
import * as path from 'node:path'

export const name = 'chipagent-config'
export const inject = ['settings', 'systemPrompt']

// -- Path constants --

const DSH_HOME = process.env.DSH_HOME || path.resolve(process.cwd(), '..', 'home')
const CONFIG_DIR = path.join(DSH_HOME, 'profiles', 'web')
const CONFIG_FILE = path.join(CONFIG_DIR, 'chipagent-config.json')

// -- chipagent-config namespace --

/**
 * settings namespace 标识。
 *
 * dsh 0.1.5（升级自 0.1.1-rc.2）起 `settingsNamespace()` 工厂被移除 —— 命名空间就是
 * 普通字符串，由 provider 在 `register()` 时按 `/^[a-z][a-z0-9-]*$/` 校验并打上 branded 类型。
 * 这里显式标注为 `SettingsNamespace`（纯类型标注，运行时即字符串），字符串值保持不变，
 * 前端 `dshSettings.update('chipagent-config', ...)` 无需改动。
 */
export const CHIPAGENT_CONFIG_NAMESPACE = 'chipagent-config' as SettingsNamespace

interface ChipAgentConfig {
  system_prompt: string
  compress_threshold: number
  agent_name: string
  temperature: string
  model_params: {
    top_p?: number | null
    max_tokens?: number | null
    frequency_penalty?: number | null
    presence_penalty?: number | null
    seed?: number | null
  }
}

const DEFAULT_CONFIG: ChipAgentConfig = {
  system_prompt: '你是ChipAgent，芯片测试工程师助手。',
  compress_threshold: 1.0,
  agent_name: 'ChipAgent',
  temperature: '',
  model_params: {
    top_p: null,
    max_tokens: null,
    frequency_penalty: null,
    presence_penalty: null,
    seed: null,
  },
}

const CONFIG_SCHEMA = z.object({
  system_prompt: z.string().default(DEFAULT_CONFIG.system_prompt),
  compress_threshold: z.number().min(0).max(1).default(DEFAULT_CONFIG.compress_threshold),
  agent_name: z.string().default(DEFAULT_CONFIG.agent_name),
  temperature: z.string().default(DEFAULT_CONFIG.temperature),
  model_params: z.any().default(DEFAULT_CONFIG.model_params),
})

function readConfigFile(): ChipAgentConfig {
  try {
    if (!fs.existsSync(CONFIG_FILE)) return { ...DEFAULT_CONFIG }
    const raw = fs.readFileSync(CONFIG_FILE, 'utf-8')
    return { ...DEFAULT_CONFIG, ...JSON.parse(raw) }
  } catch {
    return { ...DEFAULT_CONFIG }
  }
}

function writeConfigFile(data: ChipAgentConfig): void {
  const tempFile = `${CONFIG_FILE}.${process.pid}.tmp`
  try {
    const dir = path.dirname(CONFIG_FILE)
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(tempFile, JSON.stringify(data, null, 2), 'utf-8')
    fs.renameSync(tempFile, CONFIG_FILE)
  } catch (error) {
    try { fs.rmSync(tempFile, { force: true }) } catch { /* best effort cleanup */ }
    throw error
  }
}

// -- Plugin entry --

export function apply(ctx: Context): void {
  // chipagent-config namespace（Agent 设置 Tab 读写）
  const fileConfig = readConfigFile()
  const cfgEntry = { ...fileConfig }

  // 版本无关写法：只用 `ctx.settings.register()` + `scope.watch()`（0.1.1-rc.2 与 0.1.5 都有）。
  //
  // 为什么不用官方 helper：旧版导出顶层函数 `installSettingsSection()`，0.1.5 把它删掉、
  // 改成 `SettingsProvider.installSection()`。如果继续静态具名导入，一旦目标版本没有该导出，
  // ESM 会在**实例化期**直接抛错（"does not provide an export named ..."）—— 这正是本次
  // 升级后引擎起不来的原因。改调稳定 API 后，两个版本都能正常加载。
  ctx.inject(['settings'], (sctx) => {
    const scope = sctx.settings.register(CHIPAGENT_CONFIG_NAMESPACE, CONFIG_SCHEMA, { base: cfgEntry })
    // 启动时把解析后的值写一份 JSON 镜像（store 才是权威，JSON 供后端/外部读取）
    try { writeConfigFile(scope.get()) } catch { /* silent */ }
    sctx.effect(() => scope.watch(() => {
      try { writeConfigFile(scope.get()) } catch { /* silent */ }
    }))
  })

  // 把设置页"系统提示词"接入 dsh：每次组装提示词时从 settings store 读实时值，
  // 保存即下一条消息生效，无需重启。追加在 persona 之后（order>0）。
  // 注意：store 是权威（持久化于 home/settings.yaml），JSON 文件只是启动镜像。
  ctx.systemPrompt.section({
    name: 'chipagent:extra-prompt',
    order: 10,
    text: () => {
      try {
        const v = ctx.settings.get(CHIPAGENT_CONFIG_NAMESPACE) as { system_prompt?: string; agent_name?: string } | undefined
        const name = String(v?.agent_name ?? '').trim()
        const sp = String(v?.system_prompt ?? '').trim()
        return [name ? `你的名字叫${name}。` : '', sp].filter(Boolean).join('\n')
      } catch {
        return ''
      }
    },
  })
}
