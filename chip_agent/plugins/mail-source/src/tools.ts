/**
 * tools.ts — 6 个 agent 工具注册
 */
import { MailDB } from './store/mail-db';
import { OutlookCOMSource } from './sources/outlook-com';
import { buildBriefing, localDate } from './briefing';
import { detectUserAlias } from './identity';

const TOOL_OUTPUT = {
  // dsh 会用 output.schema 校验 execute 返回值：6个工具均返回字符串，契约必须声明 string
  // （此前声明 object 导致 INVALID_TOOL_OUTPUT："returned invalid output"）
  schema: { type: 'string' },
  render: (_args: any, value: any) => [{
    type: 'text',
    text: typeof value === 'string' ? value : JSON.stringify(value),
  }],
};

// 按本地时区解析 YYYY-MM-DD：dateFrom=当天0点，dateTo=当天23:59:59（避免UTC解析漏掉北京时间0-8点）
function parseDayLocal(s: any, endOfDay: boolean): number {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(String(s || ''));
  if (!m) return new Date(s).getTime() / 1000;
  return endOfDay
    ? new Date(+m[1], +m[2] - 1, +m[3], 23, 59, 59).getTime() / 1000
    : new Date(+m[1], +m[2] - 1, +m[3]).getTime() / 1000;
}

export function registerTools(ctx: any, db: MailDB, source: OutlookCOMSource) {

  // 1. mail_search — 搜索邮件
  ctx.tools?.register({
    name: 'mail_search',
    description: '搜索邮件，支持关键词、日期范围、发件人、分类过滤',
    parameters: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '搜索关键词' },
        from: { type: 'string', description: '发件人邮箱或姓名' },
        dateFrom: { type: 'string', description: '起始日期 YYYY-MM-DD' },
        dateTo: { type: 'string', description: '结束日期 YYYY-MM-DD' },
        classification: { type: 'string', description: '分类过滤 P0/P1/P2' },
        limit: { type: 'number', description: '返回数量上限', default: 20 },
      },
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      const opts: any = { limit: args.limit || 20 };
      if (args.from) opts.from = args.from;
      if (args.dateFrom) opts.dateFrom = parseDayLocal(args.dateFrom, false);
      if (args.dateTo) opts.dateTo = parseDayLocal(args.dateTo, true);
      if (args.classification) opts.classification = args.classification;

      const results = db.search(args.query || '*', opts);
      return JSON.stringify(results.map((m: any) => ({
        message_id: m.message_id,
        subject: m.subject,
        sender: m.sender_name,
        sender_email: m.sender_email,
        received_at: new Date(m.received_at * 1000).toISOString(),
        classification: m.classification,
        relevant: m.relevant,
      })), null, 2);
    },
  });

  // 2. mail_daily_briefing — 生成/查看日报
  ctx.tools?.register({
    name: 'mail_daily_briefing',
    description: '生成或查看每日邮件日报（把昨天的邮件交给大模型总结成中文日报）',
    parameters: {
      type: 'object',
      properties: {
        date: { type: 'string', description: '日期 YYYY-MM-DD，默认今天' },
      },
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      // 本地日期（toISOString 是 UTC，本地早上 8 点前会算成昨天）
      const date = args.date || localDate();
      const existing = db.getBriefing(date);
      if (existing) {
        return existing.content;
      }

      // 生成新日报：把昨天的真实邮件发给大模型总结（LLM 失败自动回退纯文本清单）
      const cfg = (ctx as any).config ?? {};
      const r = await buildBriefing(db, (ctx as any).llm ?? null, {
        logger: (ctx as any).logger,
        owner: { name: cfg.ownerName, alias: cfg.userAlias || detectUserAlias(), email: cfg.userEmail, focus: cfg.briefingFocus },
      });
      db.saveBriefing(date, r.content, r.p0, r.p1);
      return r.content;
    },
  });

  // 3. mail_get_detail — 获取邮件详情
  ctx.tools?.register({
    name: 'mail_get_detail',
    description: '获取邮件详情（含正文）。无关邮件会从Outlook实时读取',
    parameters: {
      type: 'object',
      properties: {
        message_id: { type: 'string', description: '邮件 message_id' },
      },
      required: ['message_id'],
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      const mail = db.getByMessageId(args.message_id);
      if (!mail) return '未找到该邮件';

      // 相关邮件已有正文
      if (mail.body) {
        return JSON.stringify({
          subject: mail.subject,
          sender: mail.sender_name,
          sender_email: mail.sender_email,
          received_at: new Date(mail.received_at * 1000).toISOString(),
          classification: mail.classification,
          body: mail.body,
          attachments: JSON.parse(mail.attachment_names || '[]'),
        }, null, 2);
      }

      // 无关邮件，实时从 Outlook 读
      try {
        const detail = await source.getDetail(mail.entry_id);
        return JSON.stringify({
          subject: detail.subject,
          sender: detail.senderName,
          sender_email: detail.senderEmail,
          received_at: new Date(detail.receivedTime * 1000).toISOString(),
          body: detail.body,
          attachments: detail.attachmentNames,
          note: '此邮件为实时从Outlook读取，未存入数据库',
        }, null, 2);
      } catch (err: any) {
        return `读取邮件失败: ${err.message}`;
      }
    },
  });

  // 4. mail_create_task — 从邮件创建任务
  ctx.tools?.register({
    name: 'mail_create_task',
    description: '从邮件创建待办任务',
    parameters: {
      type: 'object',
      properties: {
        message_id: { type: 'string', description: '来源邮件ID' },
        title: { type: 'string', description: '任务标题' },
        priority: { type: 'string', description: '优先级 P0/P1/P2' },
        deadline: { type: 'string', description: '截止日期 YYYY-MM-DD' },
      },
      required: ['message_id', 'title'],
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      db.createTask(args.message_id, args.title, '', args.priority, args.deadline);
      return `任务已创建: ${args.title} [${args.priority}]`;
    },
  });

  // 5. mail_list_tasks — 列出任务
  ctx.tools?.register({
    name: 'mail_list_tasks',
    description: '列出待办任务',
    parameters: {
      type: 'object',
      properties: {
        status: { type: 'string', description: '任务状态 suggested/confirmed/done' },
      },
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      const tasks = db.listTasks(args.status);
      return JSON.stringify(tasks.map((t: any) => ({
        id: t.id,
        title: t.title,
        priority: t.priority,
        status: t.status,
        deadline: t.deadline,
        source_mail: t.message_id,
      })), null, 2);
    },
  });

  // 6. mail_send_reply — 回复邮件
  ctx.tools?.register({
    name: 'mail_send_reply',
    description: '回复邮件',
    parameters: {
      type: 'object',
      properties: {
        message_id: { type: 'string', description: '原邮件ID' },
        body: { type: 'string', description: '回复内容' },
      },
      required: ['message_id', 'body'],
    },
    output: TOOL_OUTPUT,
    async execute(args: any) {
      const mail = db.getByMessageId(args.message_id);
      if (!mail) return '未找到原邮件';

      try {
        await source.sendReply(mail.entry_id, args.body);
        return '回复已发送';
      } catch (err: any) {
        return `回复失败: ${err.message}`;
      }
    },
  });

  ctx.logger?.info?.('MailSource: 6个agent工具已注册');
}
