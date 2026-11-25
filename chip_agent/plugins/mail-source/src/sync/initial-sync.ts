/**
 * initial-sync.ts — 首次加载 + 增量同步
 */
import { MailDB, MailRecord } from '../store/mail-db';
import { OutlookCOMSource, RawMail } from '../sources/outlook-com';
import { preClassify } from '../classify/keyword';
import { checkRelevance } from '../classify/relevance';
import { bootstrapSenders } from '../classify/sender-bootstrap';
import { llmClassifyBatch } from '../classify/llm-classify';
import { notifyImportant, notifyOfflineBacklog } from '../notify/win-notify';

export interface SyncStatus {
  total: number;
  done: number;
  phase: 'fetching' | 'sender_profiling' | 'classifying' | 'backfilling' | 'done';
  senderProfileTotal?: number;
  senderProfileDone?: number;
}

let currentStatus: SyncStatus = { total: 0, done: 0, phase: 'done' };

export function getSyncStatus(): SyncStatus {
  return currentStatus;
}

function sanitize(text: string): string {
  return text.replace(/(?:password|passwd|pwd|token|key)\s*[:=]\s*\S+/gi, '[REDACTED]');
}

function rawToRecord(mail: RawMail, source: 'outlook' | 'imap', relevant?: number, body?: string): MailRecord {
  return {
    message_id: mail.entryId, // Outlook EntryID 作为唯一键
    thread_id: mail.conversationId,
    source,
    entry_id: mail.entryId,
    subject: mail.subject,
    sender_name: mail.senderName,
    sender_email: mail.senderEmail,
    received_at: mail.receivedTime,
    has_attachments: mail.hasAttachments,
    attachment_names: JSON.stringify(mail.attachmentNames || []),
    attachment_sizes: JSON.stringify((mail as any).attachmentSizes || []),
    to_recipients: JSON.stringify(mail.toRecipients || []),
    cc_recipients: JSON.stringify(mail.ccRecipients || []),
    relevant,
    body: body ? sanitize(body) : undefined,
    unread: mail.unread === undefined ? null : (mail.unread ? 1 : 0),
    last_modified: mail.receivedTime,
  };
}

export async function initialSync(
  db: MailDB,
  source: OutlookCOMSource,
  ctx: any,
  config: any
): Promise<void> {
  const lookbackDays = config.initialLookbackDays || 365;
  const since = new Date();
  since.setDate(since.getDate() - lookbackDays);

  // 1. 获取总数
  currentStatus = { total: 0, done: 0, phase: 'fetching' };
  const total = await source.count(since);
  currentStatus.total = total;
  ctx.logger?.info?.(`首次拉取：共 ${total} 封邮件`);

  // 2. 分批拉取，先只存信头
  const allMails: RawMail[] = [];
  for await (const mail of source.fetch(since, (done) => {
    currentStatus.done = done;
  })) {
    const record = rawToRecord(mail, 'outlook', undefined, undefined);
    db.insertMail(record);
    allMails.push(mail);
  }

  // 3. 发件人画像建表
  currentStatus = { total: allMails.length, done: 0, phase: 'sender_profiling' };
  await bootstrapSenders(db, ctx, (done, total) => {
    currentStatus.senderProfileTotal = total;
    currentStatus.senderProfileDone = done;
  });

  // 4. 按画像补写相关邮件正文 + 分类
  currentStatus = { total: allMails.length, done: 0, phase: 'backfilling' };
  const needLLMClassify: any[] = [];

  for (const mail of allMails) {
    const sender = db.getSender(mail.senderEmail);
    let relevant = false;

    if (sender?.relevant === 1) {
      relevant = true;
      db.updateBody(mail.entryId, sanitize(mail.body || ''));
    } else if (sender?.relevant === 0) {
      relevant = false;
    } else {
      // 未画像的发件人，走判断链
      const result = checkRelevance({
        senderEmail: mail.senderEmail,
        subject: mail.subject,
        toRecipients: mail.toRecipients,
        ccRecipients: mail.ccRecipients,
      }, db, config);

      if (!result.needLLM) {
        relevant = result.relevant;
        if (relevant) {
          db.updateBody(mail.entryId, sanitize(mail.body || ''));
        }
      } else {
        // 收集起来批量 LLM 判断
        needLLMClassify.push(mail);
      }
    }

    // 相关邮件做关键词预筛
    if (relevant) {
      const pre = preClassify(mail.subject, mail.body || '', config.p0Keywords, config.p1Keywords);
      if (pre) {
        db.updateClassification(mail.entryId, pre, '关键词命中', 1);
      } else {
        // 需 LLM 分级
        needLLMClassify.push(mail);
      }
    }

    currentStatus.done++;
  }

  // 5. LLM 批量分类
  currentStatus = { total: needLLMClassify.length, done: 0, phase: 'classifying' };
  if (needLLMClassify.length > 0) {
    await llmClassifyBatch(db, ctx, needLLMClassify.map(m => ({
      message_id: m.entryId,
      subject: m.subject,
      sender_email: m.senderEmail,
      body: m.body,
    })), 'classification');
  }

  // 6. 记录同步时间
  db.setSyncState('last_sync_time', String(Math.floor(Date.now() / 1000)));
  currentStatus = { total: allMails.length, done: allMails.length, phase: 'done' };
  ctx.logger?.info?.(`首次拉取完成：${allMails.length} 封邮件`);
}

export async function incrementalSync(
  db: MailDB,
  source: OutlookCOMSource,
  ctx: any,
  config: any
): Promise<void> {
  const lastSyncStr = db.getSyncState('last_sync_time');
  const lastSync = lastSyncStr ? new Date(parseInt(lastSyncStr) * 1000) : new Date(0);

  ctx.logger?.info?.(`增量同步：从 ${lastSync.toISOString()} 开始`);

  let count = 0;
  const newMails: RawMail[] = [];

  for await (const mail of source.fetch(lastSync)) {
    const record = rawToRecord(mail, 'outlook', undefined, undefined);
    if (db.insertMail(record)) {
      count++;
      newMails.push(mail);
    }
  }

  if (count > 0) {
    ctx.logger?.info?.(`增量同步：新邮件 ${count} 封`);

    // 逐封处理
    for (const mail of newMails) {
      await processNewMail(db, source, ctx, config, mail);
    }

    // 离线补拉通知
    if (count > 5) {
      notifyOfflineBacklog(count);
    }
  }

  db.setSyncState('last_sync_time', String(Math.floor(Date.now() / 1000)));
}

/**
 * analyzeMail — P0/P1 落定后，让 LLM 用一句话说清"这封邮件要你做什么/为什么现在就要看"。
 * 20 秒超时 + 失败返回 null：弹窗绝不因为等分析而迟到（回退到分级理由或仅标题）。
 */
async function analyzeMail(ctx: any, mail: RawMail, level: string, classifyReason?: string): Promise<string | null> {
  const run = (async (): Promise<string | null> => {
    try {
      const prompt = `你是芯片测试工程师的邮件助手。下面这封邮件被评为 ${level}（${classifyReason || '重要'}）。
用不超过60字的一句话告诉收件人：这封邮件要他做什么、或者为什么必须现在关注。直接输出这句话，不要任何前缀和引号。

发件人：${mail.senderName} <${mail.senderEmail}>
主题：${mail.subject}
正文前400字：${(mail.body || '').slice(0, 400)}`;
      const chunks: string[] = [];
      const stream = await ctx.llm.stream({
        messages: [{ role: 'user', content: prompt }],
        temperature: 0,
      });
      for await (const chunk of stream) {
        if (chunk.content) chunks.push(chunk.content);
      }
      const text = chunks.join('').replace(/^[\s"']+|[\s"']+$/g, '').trim();
      return text ? text.slice(0, 120) : null;
    } catch {
      return null;
    }
  })();
  return Promise.race([run, new Promise<null>((resolve) => setTimeout(() => resolve(null), 20000))]);
}

export async function processNewMail(
  db: MailDB,
  source: OutlookCOMSource,
  ctx: any,
  config: any,
  mail: RawMail
): Promise<void> {
  // 相关性判断
  const result = checkRelevance({
    senderEmail: mail.senderEmail,
    subject: mail.subject,
    toRecipients: mail.toRecipients,
    ccRecipients: mail.ccRecipients,
  }, db, config);

  let relevant = false;
  let needClassify = false;

  if (!result.needLLM) {
    relevant = result.relevant;
  } else {
    // LLM 实时判断单封
    try {
      const prompt = `你是芯片测试工程师的邮件助手。判断这封邮件是否与ATE芯片测试工作相关。
只输出JSON：{"relevant":true,"reason":"xxx"}

发件人：${mail.senderName} <${mail.senderEmail}>
主题：${mail.subject}
正文前200字：${(mail.body || '').slice(0, 200)}`;

      const chunks: string[] = [];
      const stream = await ctx.llm.stream({
        messages: [{ role: 'user', content: prompt }],
        temperature: 0,
      });
      for await (const chunk of stream) {
        if (chunk.content) chunks.push(chunk.content);
      }
      const raw = chunks.join('');
      const match = raw.match(/\{[\s\S]*\}/);
      if (match) {
        const obj = JSON.parse(match[0]);
        relevant = obj.relevant === true;
        db.upsertSender(mail.senderEmail, mail.senderName, relevant ? 1 : 0, obj.reason || '', [mail.subject], 1);
      }
    } catch (err) {
      ctx.logger?.warn?.(`LLM 判断失败:`, err);
    }
  }

  if (!relevant) return;

  // 存正文
  db.updateBody(mail.entryId, sanitize(mail.body || ''));

  // 分类
  const pre = preClassify(mail.subject, mail.body || '', config.p0Keywords, config.p1Keywords);
  if (pre) {
    db.updateClassification(mail.entryId, pre, '关键词命中', 1);
    if (pre === 'P0' || pre === 'P1') {
      const analysis = await analyzeMail(ctx, mail, pre);
      notifyImportant(pre, { senderName: mail.senderName, subject: mail.subject, analysis });
    }
    return;
  }

  // LLM 分级
  try {
    const prompt = `你是芯片测试工程师的邮件助手。对这封邮件分类分级。
P0=紧急（停线/停机/良率告警），P1=重要（测试报告/工单/评审），P2=普通。
只输出JSON：{"classification":"P1","reason":"xxx"}

主题：${mail.subject}
正文前200字：${(mail.body || '').slice(0, 200)}`;

    const chunks: string[] = [];
    const stream = await ctx.llm.stream({
      messages: [{ role: 'user', content: prompt }],
      temperature: 0,
    });
    for await (const chunk of stream) {
      if (chunk.content) chunks.push(chunk.content);
    }
    const raw = chunks.join('');
    const match = raw.match(/\{[\s\S]*\}/);
    if (match) {
      const obj = JSON.parse(match[0]);
      db.updateClassification(mail.entryId, obj.classification || 'P2', obj.reason || '', 1);
      const cls = obj.classification === 'P0' || obj.classification === 'P1' ? obj.classification : null;
      if (cls) {
        const analysis = await analyzeMail(ctx, mail, cls, obj.reason);
        notifyImportant(cls, { senderName: mail.senderName, subject: mail.subject, analysis: analysis || obj.reason });
      }
    }
  } catch (err) {
    ctx.logger?.warn?.(`LLM 分类失败:`, err);
  }
}
