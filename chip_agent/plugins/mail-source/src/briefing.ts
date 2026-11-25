/**
 * briefing.ts — 每日邮件日报生成（LLM 总结）
 *
 * 用户要的形态：**把昨天的真实邮件内容发给大模型，让它写成一份人话总结**，
 * 而不是按 P0/P1 分级数个数（那版只有 "P0 0 封 / P1 0 封"，用户明确不要）。
 *
 * 时间窗：昨天 00:00 → 今天 00:00（本地时间）；昨天一封没有 → 回退最近 24 小时；
 * 还没有 → 直接出「没有新邮件」版本（不浪费 LLM 调用）。
 *
 * LLM 调用形态与 classify/llm-classify.ts 一致（ctx.llm.stream，生产已验证）。
 * LLM 失败/不可用 → 回退到纯文本清单，保证日报永不缺席。
 * 日期一律本地时间（toISOString 是 UTC，早上 8 点前会算成昨天）。
 */
import * as fs from 'fs';
import * as path from 'path';
import { MailDB } from './store/mail-db';

/**
 * 文件调试日志（2026-10-19）：ctx.logger 在引擎插件上下文里是哑的，
 * 简报生成失败时错误被整个吞掉、无从排查。关键路径写这里。
 */
const DEBUG_LOG = path.join(
  process.env.CHIP_HOME || 'D:/ChipAgent',
  'data', 'mail', 'briefing.log',
);
export function debugLog(msg: string): void {
  try {
    fs.mkdirSync(path.dirname(DEBUG_LOG), { recursive: true });
    fs.appendFileSync(DEBUG_LOG, `[${new Date().toISOString()}] ${msg}\n`, 'utf8');
  } catch { /* 日志失败不影响主流程 */ }
}

export function localDate(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** 送给 LLM 的单封邮件材料（收件人/抄送是判断"点名我"还是"群发抄送"的关键信号） */
function digestItem(m: any): any {
  const body = String(m.body || '').replace(/\s+/g, ' ').trim();
  const to = String(m.to_recipients || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const cc = String(m.cc_recipients || '').replace(/\s+/g, ' ').trim().slice(0, 60);
  return {
    时间: m.received_at ? new Date(m.received_at * 1000).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '',
    发件人: m.sender_name || m.sender_email || '',
    ...(to ? { 收件人: to } : {}),
    ...(cc ? { 抄送: cc } : {}),
    主题: m.subject || '(无主题)',
    分级: m.classification || '未分级',
    正文摘录: body ? body.slice(0, 240) : '(无正文)',
  };
}

/** 纯文本回退版（LLM 不可用时也不开天窗） */
function plainSummary(dateStr: string, mails: any[], tasks: any[]): string {
  const p0 = mails.filter((m) => m.classification === 'P0');
  const p1 = mails.filter((m) => m.classification === 'P1');
  return [
    `## 邮件日报 ${dateStr}`,
    ``,
    `共收到 ${mails.length} 封邮件。`,
    ``,
    `### P0 紧急 (${p0.length} 封)`,
    ...(p0.length ? p0.map((m) => `- ${m.subject} — ${m.sender_name}`) : ['- 无']),
    ``,
    `### P1 重要 (${p1.length} 封)`,
    ...(p1.length ? p1.map((m) => `- ${m.subject} — ${m.sender_name}`) : ['- 无']),
    ``,
    `### 待办任务 (${tasks.length} 个)`,
    ...(tasks.length ? tasks.map((t) => `- [${t.priority}] ${t.title}`) : ['- 无']),
  ].join('\n');
}

export interface BriefingResult {
  content: string;
  p0: number;
  p1: number;
  tasks: number;
  mailCount: number;
  usedLLM: boolean;
}

/**
 * 生成（但不落库——落库由调用方决定 key 与时机）一份日报内容。
 * @param llm 引擎的 llm 服务（ctx.llm）；传 null/undefined 直接走纯文本
 * @param opts.owner 用户身份（name/alias/email/focus，来自插件配置）——发给 LLM 判断"与我相关"，
 *   否则它分不清点名罗工和群发抄送，把无关项目也塞进「需要处理」（用户明确反馈过）
 */
export async function buildBriefing(db: MailDB, llm: any | null, opts?: {
  logger?: any;
  now?: Date;
  owner?: { name?: string; alias?: string; email?: string; focus?: string };
  /** false = LLM 失败时不落纯文本回退版，直接抛错（调用方择机重试） */
  allowFallback?: boolean;
}): Promise<BriefingResult> {
  const now = opts?.now ?? new Date();
  const logger = opts?.logger;
  const owner = opts?.owner ?? {};

  const dayStart = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 1000;
  const y = new Date(now);
  y.setDate(y.getDate() - 1);
  const yStart = Math.floor(dayStart(y));
  const tStart = Math.floor(dayStart(now));

  // 首选「昨天」；昨天没邮件 → 最近 24 小时兜底（用户口语里的"昨天"其实是"最近没看的"）
  let mails = db.getMailsBetween(yStart, tStart);
  let windowLabel = `${localDate(y)}（昨天）`;
  if (mails.length === 0) {
    mails = db.getMailsBetween(tStart - 86400, Math.floor(now.getTime() / 1000) + 60);
    windowLabel = '最近 24 小时';
  }

  const tasks = db.listTasks('confirmed');
  const p0 = mails.filter((m) => m.classification === 'P0');
  const p1 = mails.filter((m) => m.classification === 'P1');

  if (mails.length === 0) {
    return {
      content: `## 邮件日报 ${localDate(now)}\n\n${windowLabel}没有收到新邮件，一切安静。\n\n### 待办任务 (${tasks.length} 个)\n${tasks.length ? tasks.map((t) => `- [${t.priority}] ${t.title}`).join('\n') : '- 无'}`,
      p0: 0, p1: 0, tasks: tasks.length, mailCount: 0, usedLLM: false,
    };
  }

  // 材料上限：40 封（超出丢弃 P2 尾部，P0/P1 永远保留），正文摘录在 digestItem 里截 240 字
  const digest = mails.slice(0, 40).map(digestItem);

  let content = '';
  let usedLLM = false;
  let llmError: any = null;
  if (llm?.stream) {
    try {
      debugLog(`buildBriefing：走 LLM 总结（${mails.length} 封材料，窗口=${windowLabel}）`);
      const ownerName = owner.name || owner.alias || '用户';
      const identity = [owner.alias, owner.email].filter(Boolean).join(' / ');
      const focusLine = owner.focus ? `\n用户补充说明（判断相关性时优先参考）：${owner.focus}\n` : '';
      const prompt = `你是芯片测试工程师 ${ownerName}${identity ? `（账号/邮箱 ${identity}）` : ''} 的邮件助手。以下是${windowLabel}收到的 ${mails.length} 封邮件原始信息，请据此写一份简洁的中文日报，要求：

1. 先对每封邮件做相关性判断——它是否需要用户本人行动：
   - 只有「直接发给用户 / 正文点名（如姓名"${ownerName}"或其简称/花名/账号）/ 指派给他人的审批或任务但用户是当事人 / 用户负责项目的异常告警」才进「需要处理」；
   - 用户参与项目的例行进展同步、工资/行政/系统通知 → 归入「知道就行」，不用展开；
   - 与用户无关的项目（他人负责、明显群发/抄送）、广告推广 → 并入「其他」，一句话带过，不要列出项目名细节。
2. 开头 1-2 句总览：共几封邮件、整体情况（忙碌/安静）、有没有必须马上关注的。
3. 小节「需要处理」：逐条一行——主题、发件人、一句话说清要做什么。没有就写"无"。
4. 小节「知道就行」：与用户相关但无需行动的，合并 1-2 行；没有就写"无"。
5. 小节「其他」：无关邮件合并概述，一两行即可。
6. 判断时可参考收件人/抄送（只发给一个人比群发更可能是点名）、正文里的指名词。
7. 结尾如有待办任务附一行任务数。
8. 全文不超过 15 行，直接输出日报本身，不要开场白。
${focusLine}
邮件列表（JSON）：
${JSON.stringify(digest, null, 1)}

待办任务（已确认，${tasks.length} 个）：${tasks.map((t) => t.title).join('；') || '无'}`;

      // 2026-10-19 修复：LLM 挂起（既不吐 chunk 也不报错）会让 tick 永远停在这一帧，
      // 当天简报无声失踪——加 180s 硬超时，超时按失败处理走纯文本回退。
      const LLM_TIMEOUT_MS = 180 * 1000;
      const collect = async (): Promise<string> => {
        // 2026-10-19 根因修复：引擎 llm.stream 的协议是
        //   a) GenerateOptions 必须带 provider/model（缺 provider → NO_ADAPTER，
        //      被转成一个 error finish 块而不抛异常 → 拼出空串）
        //   b) 流块是类型化事件：文本在 text-delta.text，根本没有 .content 字段
        //   c) Message.content 是内容块数组，不是纯字符串
        // 旧代码三点全错，所以简报的 LLM 总结从来没真正调过模型。
        const provider = String(process.env.CHIP_LLM_PROVIDER || 'halo');
        const model = String(process.env.CHIP_LLM_MODEL || 'glm-5.2');
        const { randomUUID } = await import('node:crypto');
        const chunks: string[] = [];
        const stream = await llm.stream({
          provider,
          model,
          messages: [{
            id: randomUUID(),
            role: 'user',
            content: [{ type: 'text', text: prompt }],
            source: { kind: 'plugin', plugin: 'mail-source' },
          }],
          temperature: 0.3,
          maxTokens: 2048,
        });
        let finishKind = '';
        let finishMsg = '';
        for await (const chunk of stream) {
          if (chunk.type === 'text-delta' && chunk.text) chunks.push(chunk.text);
          else if (chunk.type === 'finish') {
            const r: any = chunk.reason;
            finishKind = String(r?.kind ?? r ?? '');
            finishMsg = r?.failure?.message ? String(r.failure.message) : '';
          }
        }
        if (finishKind === 'error') {
          throw new Error('LLM 流式调用失败: ' + (finishMsg || finishKind));
        }
        return chunks.join('').trim();
      };
      content = await Promise.race([
        collect(),
        new Promise<never>((_, rej) =>
          setTimeout(() => rej(new Error('LLM 总结超时（180s），回退纯文本')), LLM_TIMEOUT_MS),
        ),
      ]);
      if (!content) throw new Error('LLM 返回为空');
      usedLLM = true;
    } catch (e: any) {
      llmError = e;
      debugLog('LLM 总结失败: ' + ((e && (e.stack || e.message)) || e));
      logger?.warn?.('MailSource: 日报 LLM 总结失败，回退纯文本:', e?.message || e);
      content = '';
    }
  }

  // 允许调用方禁止回退（引擎刚启动 halo 适配器还没注册完时先重试，别把纯文本钉死在当天）
  if (!content) {
    if (opts?.allowFallback === false) {
      throw llmError || new Error('LLM 不可用且 allowFallback=false');
    }
    content = plainSummary(localDate(now), mails, tasks);
  }
  return { content, p0: p0.length, p1: p1.length, tasks: tasks.length, mailCount: mails.length, usedLLM };
}
