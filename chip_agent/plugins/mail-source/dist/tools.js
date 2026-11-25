var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
var tools_exports = {};
__export(tools_exports, {
  registerTools: () => registerTools
});
module.exports = __toCommonJS(tools_exports);
var import_briefing = require("./briefing");
var import_identity = require("./identity");
const TOOL_OUTPUT = {
  // dsh 会用 output.schema 校验 execute 返回值：6个工具均返回字符串，契约必须声明 string
  // （此前声明 object 导致 INVALID_TOOL_OUTPUT："returned invalid output"）
  schema: { type: "string" },
  render: (_args, value) => [{
    type: "text",
    text: typeof value === "string" ? value : JSON.stringify(value)
  }]
};
function parseDayLocal(s, endOfDay) {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(String(s || ""));
  if (!m) return new Date(s).getTime() / 1e3;
  return endOfDay ? new Date(+m[1], +m[2] - 1, +m[3], 23, 59, 59).getTime() / 1e3 : new Date(+m[1], +m[2] - 1, +m[3]).getTime() / 1e3;
}
function registerTools(ctx, db, source) {
  ctx.tools?.register({
    name: "mail_search",
    description: "搜索邮件，支持关键词、日期范围、发件人、分类过滤",
    parameters: {
      type: "object",
      properties: {
        query: { type: "string", description: "搜索关键词" },
        from: { type: "string", description: "发件人邮箱或姓名" },
        dateFrom: { type: "string", description: "起始日期 YYYY-MM-DD" },
        dateTo: { type: "string", description: "结束日期 YYYY-MM-DD" },
        classification: { type: "string", description: "分类过滤 P0/P1/P2" },
        limit: { type: "number", description: "返回数量上限", default: 20 }
      }
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      const opts = { limit: args.limit || 20 };
      if (args.from) opts.from = args.from;
      if (args.dateFrom) opts.dateFrom = parseDayLocal(args.dateFrom, false);
      if (args.dateTo) opts.dateTo = parseDayLocal(args.dateTo, true);
      if (args.classification) opts.classification = args.classification;
      const results = db.search(args.query || "*", opts);
      return JSON.stringify(results.map((m) => ({
        message_id: m.message_id,
        subject: m.subject,
        sender: m.sender_name,
        sender_email: m.sender_email,
        received_at: new Date(m.received_at * 1e3).toISOString(),
        classification: m.classification,
        relevant: m.relevant
      })), null, 2);
    }
  });
  ctx.tools?.register({
    name: "mail_daily_briefing",
    description: "生成或查看每日邮件日报（把昨天的邮件交给大模型总结成中文日报）",
    parameters: {
      type: "object",
      properties: {
        date: { type: "string", description: "日期 YYYY-MM-DD，默认今天" }
      }
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      const date = args.date || (0, import_briefing.localDate)();
      const existing = db.getBriefing(date);
      if (existing) {
        return existing.content;
      }
      const cfg = ctx.config ?? {};
      const r = await (0, import_briefing.buildBriefing)(db, ctx.llm ?? null, {
        logger: ctx.logger,
        owner: { name: cfg.ownerName, alias: cfg.userAlias || (0, import_identity.detectUserAlias)(), email: cfg.userEmail, focus: cfg.briefingFocus }
      });
      db.saveBriefing(date, r.content, r.p0, r.p1);
      return r.content;
    }
  });
  ctx.tools?.register({
    name: "mail_get_detail",
    description: "获取邮件详情（含正文）。无关邮件会从Outlook实时读取",
    parameters: {
      type: "object",
      properties: {
        message_id: { type: "string", description: "邮件 message_id" }
      },
      required: ["message_id"]
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      const mail = db.getByMessageId(args.message_id);
      if (!mail) return "未找到该邮件";
      if (mail.body) {
        return JSON.stringify({
          subject: mail.subject,
          sender: mail.sender_name,
          sender_email: mail.sender_email,
          received_at: new Date(mail.received_at * 1e3).toISOString(),
          classification: mail.classification,
          body: mail.body,
          attachments: JSON.parse(mail.attachment_names || "[]")
        }, null, 2);
      }
      try {
        const detail = await source.getDetail(mail.entry_id);
        return JSON.stringify({
          subject: detail.subject,
          sender: detail.senderName,
          sender_email: detail.senderEmail,
          received_at: new Date(detail.receivedTime * 1e3).toISOString(),
          body: detail.body,
          attachments: detail.attachmentNames,
          note: "此邮件为实时从Outlook读取，未存入数据库"
        }, null, 2);
      } catch (err) {
        return `读取邮件失败: ${err.message}`;
      }
    }
  });
  ctx.tools?.register({
    name: "mail_create_task",
    description: "从邮件创建待办任务",
    parameters: {
      type: "object",
      properties: {
        message_id: { type: "string", description: "来源邮件ID" },
        title: { type: "string", description: "任务标题" },
        priority: { type: "string", description: "优先级 P0/P1/P2" },
        deadline: { type: "string", description: "截止日期 YYYY-MM-DD" }
      },
      required: ["message_id", "title"]
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      db.createTask(args.message_id, args.title, "", args.priority, args.deadline);
      return `任务已创建: ${args.title} [${args.priority}]`;
    }
  });
  ctx.tools?.register({
    name: "mail_list_tasks",
    description: "列出待办任务",
    parameters: {
      type: "object",
      properties: {
        status: { type: "string", description: "任务状态 suggested/confirmed/done" }
      }
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      const tasks = db.listTasks(args.status);
      return JSON.stringify(tasks.map((t) => ({
        id: t.id,
        title: t.title,
        priority: t.priority,
        status: t.status,
        deadline: t.deadline,
        source_mail: t.message_id
      })), null, 2);
    }
  });
  ctx.tools?.register({
    name: "mail_send_reply",
    description: "回复邮件",
    parameters: {
      type: "object",
      properties: {
        message_id: { type: "string", description: "原邮件ID" },
        body: { type: "string", description: "回复内容" }
      },
      required: ["message_id", "body"]
    },
    output: TOOL_OUTPUT,
    async execute(args) {
      const mail = db.getByMessageId(args.message_id);
      if (!mail) return "未找到原邮件";
      try {
        await source.sendReply(mail.entry_id, args.body);
        return "回复已发送";
      } catch (err) {
        return `回复失败: ${err.message}`;
      }
    }
  });
  ctx.logger?.info?.("MailSource: 6个agent工具已注册");
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  registerTools
});
