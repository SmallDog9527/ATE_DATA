/**
 * llm-classify.ts — LLM 批量分类（相关性 + P0/P1/P2 分级）
 */
import { MailDB } from '../store/mail-db';

const BATCH_SIZE = 20;

export async function llmClassifyBatch(
  db: MailDB,
  ctx: any,
  mails: Array<{ message_id: string; subject: string; sender_email: string; body?: string }>,
  type: 'relevance' | 'classification'
): Promise<void> {
  for (let i = 0; i < mails.length; i += BATCH_SIZE) {
    const batch = mails.slice(i, i + BATCH_SIZE);
    try {
      const result = await classifyWithLLM(ctx, batch, type);
      if (Array.isArray(result)) {
        for (const item of result) {
          if (type === 'relevance') {
            db.upsertSender(
              item.email,
              '',
              item.relevant ? 1 : 0,
              item.reason || '',
              [],
              0
            );
          } else {
            db.updateClassification(
              item.message_id,
              item.classification || 'P2',
              item.reason || '',
              1
            );
          }
        }
      }
    } catch (err) {
      ctx.logger?.warn?.('LLM batch failed, skipping:', err);
    }
  }
}

async function classifyWithLLM(
  ctx: any,
  batch: any[],
  type: 'relevance' | 'classification'
): Promise<any[]> {
  let prompt: string;

  if (type === 'relevance') {
    const input = batch.map(m => ({
      email: m.sender_email,
      subjects: [m.subject],
    }));
    prompt = `你是芯片测试工程师的邮件助手。判断以下发件人的邮件是否与ATE芯片测试工作相关。
同事/领导/供应商/测试相关=相关，系统通知/newsletter/社交平台/广告=无关。
只输出JSON数组，不要其他文字。

输入：
${JSON.stringify(input, null, 0)}

输出格式：
[{"email":"xxx","relevant":true,"reason":"xxx"}]`;
  } else {
    const input = batch.map(m => ({
      message_id: m.message_id,
      subject: m.subject,
      preview: (m.body || '').slice(0, 200),
    }));
    prompt = `你是芯片测试工程师的邮件助手。对以下邮件进行分类分级。
P0=紧急（停线/停机/良率告警/产线异常），P1=重要（测试报告/工单/评审），P2=普通。
只输出JSON数组，不要其他文字。

输入：
${JSON.stringify(input, null, 0)}

输出格式：
[{"message_id":"xxx","classification":"P1","reason":"xxx"}]`;
  }

  // 2026-10-19 根因修复：同 briefing.ts——旧调用缺 provider/model、读不存在的
  // chunk.content 字段，LLM 分类从来没真正跑过（一直靠 keyword 兜底）。
  const provider = String(process.env.CHIP_LLM_PROVIDER || 'halo');
  const model = String(process.env.CHIP_LLM_MODEL || 'glm-5.2');
  const { randomUUID } = await import('node:crypto');
  const chunks: string[] = [];
  const stream = await ctx.llm.stream({
    provider,
    model,
    messages: [{
      id: randomUUID(),
      role: 'user',
      content: [{ type: 'text', text: prompt }],
      source: { kind: 'plugin', plugin: 'mail-source' },
    }],
    temperature: 0,
    maxTokens: 4096,
  });

  for await (const chunk of stream) {
    if (chunk.type === 'text-delta' && chunk.text) chunks.push(chunk.text);
  }

  const raw = chunks.join('');
  return parseJsonFromLLM(raw);
}

function parseJsonFromLLM(raw: string): any[] {
  // 提取 JSON 数组
  const match = raw.match(/\[[\s\S]*\]/);
  if (!match) return [];
  try {
    return JSON.parse(match[0]);
  } catch {
    return [];
  }
}
