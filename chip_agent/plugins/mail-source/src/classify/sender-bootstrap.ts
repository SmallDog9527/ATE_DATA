/**
 * sender-bootstrap.ts — 首次发件人画像建表
 * 按发件人维度分组，每个取代表性邮件，批量交 LLM 判断
 */
import { MailDB } from '../store/mail-db';
import { llmClassifyBatch } from './llm-classify';

const BATCH_SIZE = 20;

export async function bootstrapSenders(
  db: MailDB,
  ctx: any,
  onProgress?: (done: number, total: number) => void
): Promise<void> {
  // 获取所有未画像的发件人
  const unprofiled = db.getUnprofiledSenders();
  const total = unprofiled.length;
  if (total === 0) return;

  ctx.logger?.info?.(`发件人画像建表：共 ${total} 个待判断`);

  // 收集每个发件人的代表性主题
  const senderData: Array<{
    email: string;
    name: string;
    subjects: string[];
    mail_count: number;
  }> = [];

  for (const s of unprofiled) {
    const samples = db.getSenderSubjects(s.sender_email, 2);
    senderData.push({
      email: s.sender_email,
      name: s.sender_name || '',
      subjects: samples.map((m: any) => m.subject || ''),
      mail_count: samples.length,
    });
  }

  // 批量 LLM 判断
  for (let i = 0; i < senderData.length; i += BATCH_SIZE) {
    const batch = senderData.slice(i, i + BATCH_SIZE);

    try {
      const prompt = `你是芯片测试工程师的邮件助手。判断以下发件人的邮件是否与ATE芯片测试工作相关。
考虑：同事/领导/供应商/测试相关=相关，系统通知/newsletter/社交平台/广告=无关。
只输出JSON数组，不要其他文字。

输入：
${JSON.stringify(batch.map(s => ({ email: s.email, subjects: s.subjects })), null, 0)}

输出格式：
[{"email":"xxx","relevant":true,"reason":"xxx"}]`;

      const chunks: string[] = [];
      const stream = await ctx.llm.stream({
        messages: [{ role: 'user', content: prompt }],
        temperature: 0,
      });
      for await (const chunk of stream) {
        if (chunk.content) chunks.push(chunk.content);
      }
      const raw = chunks.join('');
      const results = parseJsonFromLLM(raw);

      for (const r of results) {
        const sd = batch.find(s => s.email === r.email);
        if (sd) {
          db.upsertSender(
            sd.email,
            sd.name,
            r.relevant ? 1 : 0,
            r.reason || '',
            sd.subjects,
            sd.mail_count
          );
        }
      }
    } catch (err) {
      ctx.logger?.warn?.(`发件人画像批次失败:`, err);
    }

    if (onProgress) {
      onProgress(Math.min(i + BATCH_SIZE, total), total);
    }
  }

  ctx.logger?.info?.(`发件人画像建表完成`);
}

function parseJsonFromLLM(raw: string): any[] {
  const match = raw.match(/\[[\s\S]*\]/);
  if (!match) return [];
  try {
    return JSON.parse(match[0]);
  } catch {
    return [];
  }
}
