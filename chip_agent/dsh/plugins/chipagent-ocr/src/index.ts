/**
 * ChipAgent Auto-OCR Plugin — native TypeScript DSH plugin.
 *
 * Implements the 3-tier image handling strategy on `agent/pre-step`:
 * 1. If the active model supports native image input (`inputModalities` includes `'image'`),
 *    keep image parts untouched so the multimodal model reads them directly.
 * 2. If the active model is text-only and the message has image parts without valid OCR text,
 *    call backend `POST /api/ocr` (configured vision OCR model first, rapidocr-onnxruntime fallback).
 * 3. Inject OCR text into the user message and strip `image` parts for text-only models.
 *
 * @module chipagent-ocr
 */

import type { Context } from '@deepseek-ai/cordis'
import type { Agent, PreStepDecision } from '@deepseek-ai/dsh-agent'
import type { ImageMediaType } from '@deepseek-ai/dsh-attachment'
import type { UserMessage, UserMessagePart } from '@deepseek-ai/dsh-session'

export const name = 'chipagent-ocr'
export const inject = ['attachments', 'llm']

const BACKEND_PORT = Number(process.env.PORT || 1234)
const BACKEND_OCR_URL = `http://127.0.0.1:${BACKEND_PORT}/api/ocr`
const AGENT_API_KEY = (process.env.AGENT_API_KEY || '').trim()

const EXT_BY_MIME: Record<ImageMediaType, string> = {
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'image/webp': '.webp',
  'image/gif': '.gif',
}

interface RoutePair {
  provider: string
  model: string
}

function hasFrontendOcrText(parts: readonly UserMessagePart[]): boolean {
  return parts.some(
    (p) =>
      p.type === 'text'
      && p.text.includes('【图片:')
      && p.text.includes('OCR')
      && !p.text.includes('[OCR 失败]')
      && !p.text.includes('[图片自动识别失败'),
  )
}

function buildFilename(nameOpt: string | undefined, mediaType: ImageMediaType, index: number): string {
  const ext = EXT_BY_MIME[mediaType] || '.png'
  const raw = (nameOpt || `screenshot-${index + 1}${ext}`).trim()
  const dot = raw.lastIndexOf('.')
  if (dot >= 0) {
    const curExt = raw.slice(dot).toLowerCase()
    if (['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'].includes(curExt)) {
      return raw
    }
  }
  return `${raw}${ext}`
}

async function runBackendOcr(
  bytes: Uint8Array,
  mediaType: ImageMediaType,
  filename: string,
  signal: AbortSignal,
): Promise<{ ok: boolean; text: string }> {
  const form = new FormData()
  const copy = new Uint8Array(bytes.byteLength)
  copy.set(bytes)
  const blob = new Blob([copy.buffer], { type: mediaType })
  form.append('file', blob, filename)

  const headers: Record<string, string> = {}
  if (AGENT_API_KEY) {
    headers['X-API-Key'] = AGENT_API_KEY
  }

  const resp = await fetch(BACKEND_OCR_URL, {
    method: 'POST',
    headers,
    body: form,
    signal,
  })
  const data = (await resp.json().catch(() => null)) as { ok?: boolean; text?: string } | null
  if (!resp.ok || !data) {
    return { ok: false, text: `OCR service returned HTTP ${resp.status}` }
  }
  return {
    ok: Boolean(data.ok),
    text: String(data.text || '').trim(),
  }
}

export function apply(ctx: Context): void {
  const selectedRouteByAgent = new WeakMap<Agent, RoutePair>()

  // Capture the active provider/model resolved for this turn before agent/pre-step runs.
  ctx.on(
    'system-prompt/assemble',
    async (assembly, context, next) => {
      const assembled = await next()
      const agent = context?.agent
      const vars = assembled?.variables as Record<string, unknown> | undefined
      const provider = typeof vars?.provider === 'string' ? vars.provider.trim() : ''
      const model = typeof vars?.model === 'string' ? vars.model.trim() : ''
      if (agent && provider && model) {
        selectedRouteByAgent.set(agent, { provider, model })
      }
      return assembled
    },
    { prepend: true },
  )

  async function modelSupportsImages(agent: Agent, signal: AbortSignal): Promise<boolean> {
    const headerCfg = agent.session.requestHeader()?.config
    const tracked = selectedRouteByAgent.get(agent)
    const provider = tracked?.provider || agent.options.provider || headerCfg?.provider || ''
    const model = tracked?.model || agent.options.model || headerCfg?.model || ''
    if (!provider || !model) return true
    try {
      const info = await ctx.llm.resolveModelInfo(provider, model, signal)
      if (info.inputModalities === undefined) return true
      return info.inputModalities.includes('image')
    } catch (error: unknown) {
      ctx.logger.warn(
        `[chipagent-ocr] failed to resolve model modalities for ${provider}/${model}: ${String(error)}`,
      )
      return true
    }
  }

  ctx.on(
    'agent/pre-step',
    async ({ agent, messages, signal }, next): Promise<PreStepDecision> => {
      const decision = await next()
      if (decision.kind === 'reject' || signal.aborted) return decision

      const hasAnyImage = decision.messages.some(
        (m) => m.role === 'user' && Array.isArray(m.content) && m.content.some((p) => p.type === 'image'),
      )
      if (!hasAnyImage) return decision

      // Tier 1: Multimodal models read images natively without forced OCR delay.
      const supportsImages = await modelSupportsImages(agent, signal)
      if (supportsImages) return decision

      // Tier 2 & 3: Text-only model — run backend OCR (vision_api -> rapidocr) and strip images.
      const rewritten: UserMessage[] = []
      let changed = false

      for (const msg of decision.messages) {
        if (msg.role !== 'user' || !Array.isArray(msg.content) || !msg.content.some((p) => p.type === 'image')) {
          rewritten.push(msg)
          continue
        }

        const alreadyHasOcr = hasFrontendOcrText(msg.content)
        const nextParts: UserMessagePart[] = []
        const ocrTexts: string[] = []
        let imgIndex = 0

        for (const part of msg.content) {
          if (part.type !== 'image') {
            nextParts.push(part)
            continue
          }
          changed = true
          if (alreadyHasOcr) {
            imgIndex += 1
            continue
          }
          const filename = buildFilename(part.attachment.name, part.attachment.mediaType, imgIndex)
          imgIndex += 1
          try {
            const stored = await ctx.attachments.readImage(part.attachment, signal)
            const ocrRes = await runBackendOcr(stored.data, part.attachment.mediaType, filename, signal)
            if (ocrRes.ok && ocrRes.text) {
              ocrTexts.push(`[Image OCR: ${filename}]\n${ocrRes.text}`)
            } else {
              ocrTexts.push(`[Image OCR failed for ${filename}: ${ocrRes.text || 'no text recognized'}]`)
            }
          } catch (error: unknown) {
            if (signal.aborted) throw error
            const errMsg = error instanceof Error ? error.message : String(error)
            ocrTexts.push(`[Image OCR error for ${filename}: ${errMsg}]`)
          }
        }

        if (ocrTexts.length > 0) {
          nextParts.push({ type: 'text', text: ocrTexts.join('\n\n') })
        }
        if (nextParts.length === 0) {
          nextParts.push({ type: 'text', text: '[Image attachment could not be processed]' })
        }

        rewritten.push({ ...msg, content: nextParts })
      }

      if (!changed) return decision
      return { ...decision, messages: rewritten }
    },
    { prepend: true },
  )
}
