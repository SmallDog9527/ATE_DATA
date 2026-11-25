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
var initial_sync_exports = {};
__export(initial_sync_exports, {
  getSyncStatus: () => getSyncStatus,
  incrementalSync: () => incrementalSync,
  initialSync: () => initialSync,
  processNewMail: () => processNewMail
});
module.exports = __toCommonJS(initial_sync_exports);
var import_keyword = require("../classify/keyword");
var import_relevance = require("../classify/relevance");
var import_sender_bootstrap = require("../classify/sender-bootstrap");
var import_llm_classify = require("../classify/llm-classify");
var import_win_notify = require("../notify/win-notify");
let currentStatus = { total: 0, done: 0, phase: "done" };
function getSyncStatus() {
  return currentStatus;
}
function sanitize(text) {
  return text.replace(/(?:password|passwd|pwd|token|key)\s*[:=]\s*\S+/gi, "[REDACTED]");
}
function rawToRecord(mail, source, relevant, body) {
  return {
    message_id: mail.entryId,
    // Outlook EntryID 作为唯一键
    thread_id: mail.conversationId,
    source,
    entry_id: mail.entryId,
    subject: mail.subject,
    sender_name: mail.senderName,
    sender_email: mail.senderEmail,
    received_at: mail.receivedTime,
    has_attachments: mail.hasAttachments,
    attachment_names: JSON.stringify(mail.attachmentNames || []),
    attachment_sizes: JSON.stringify(mail.attachmentSizes || []),
    to_recipients: JSON.stringify(mail.toRecipients || []),
    cc_recipients: JSON.stringify(mail.ccRecipients || []),
    relevant,
    body: body ? sanitize(body) : void 0,
    unread: mail.unread === void 0 ? null : mail.unread ? 1 : 0,
    last_modified: mail.receivedTime
  };
}
async function initialSync(db, source, ctx, config) {
  const lookbackDays = config.initialLookbackDays || 365;
  const since = /* @__PURE__ */ new Date();
  since.setDate(since.getDate() - lookbackDays);
  currentStatus = { total: 0, done: 0, phase: "fetching" };
  const total = await source.count(since);
  currentStatus.total = total;
  ctx.logger?.info?.(`首次拉取：共 ${total} 封邮件`);
  const allMails = [];
  for await (const mail of source.fetch(since, (done) => {
    currentStatus.done = done;
  })) {
    const record = rawToRecord(mail, "outlook", void 0, void 0);
    db.insertMail(record);
    allMails.push(mail);
  }
  currentStatus = { total: allMails.length, done: 0, phase: "sender_profiling" };
  await (0, import_sender_bootstrap.bootstrapSenders)(db, ctx, (done, total2) => {
    currentStatus.senderProfileTotal = total2;
    currentStatus.senderProfileDone = done;
  });
  currentStatus = { total: allMails.length, done: 0, phase: "backfilling" };
  const needLLMClassify = [];
  for (const mail of allMails) {
    const sender = db.getSender(mail.senderEmail);
    let relevant = false;
    if (sender?.relevant === 1) {
      relevant = true;
      db.updateBody(mail.entryId, sanitize(mail.body || ""));
    } else if (sender?.relevant === 0) {
      relevant = false;
    } else {
      const result = (0, import_relevance.checkRelevance)({
        senderEmail: mail.senderEmail,
        subject: mail.subject,
        toRecipients: mail.toRecipients,
        ccRecipients: mail.ccRecipients
      }, db, config);
      if (!result.needLLM) {
        relevant = result.relevant;
        if (relevant) {
          db.updateBody(mail.entryId, sanitize(mail.body || ""));
        }
      } else {
        needLLMClassify.push(mail);
      }
    }
    if (relevant) {
      const pre = (0, import_keyword.preClassify)(mail.subject, mail.body || "", config.p0Keywords, config.p1Keywords);
      if (pre) {
        db.updateClassification(mail.entryId, pre, "关键词命中", 1);
      } else {
        needLLMClassify.push(mail);
      }
    }
    currentStatus.done++;
  }
  currentStatus = { total: needLLMClassify.length, done: 0, phase: "classifying" };
  if (needLLMClassify.length > 0) {
    await (0, import_llm_classify.llmClassifyBatch)(db, ctx, needLLMClassify.map((m) => ({
      message_id: m.entryId,
      subject: m.subject,
      sender_email: m.senderEmail,
      body: m.body
    })), "classification");
  }
  db.setSyncState("last_sync_time", String(Math.floor(Date.now() / 1e3)));
  currentStatus = { total: allMails.length, done: allMails.length, phase: "done" };
  ctx.logger?.info?.(`首次拉取完成：${allMails.length} 封邮件`);
}
async function incrementalSync(db, source, ctx, config) {
  const lastSyncStr = db.getSyncState("last_sync_time");
  const lastSync = lastSyncStr ? new Date(parseInt(lastSyncStr) * 1e3) : /* @__PURE__ */ new Date(0);
  ctx.logger?.info?.(`增量同步：从 ${lastSync.toISOString()} 开始`);
  let count = 0;
  const newMails = [];
  for await (const mail of source.fetch(lastSync)) {
    const record = rawToRecord(mail, "outlook", void 0, void 0);
    if (db.insertMail(record)) {
      count++;
      newMails.push(mail);
    }
  }
  if (count > 0) {
    ctx.logger?.info?.(`增量同步：新邮件 ${count} 封`);
    for (const mail of newMails) {
      await processNewMail(db, source, ctx, config, mail);
    }
    if (count > 5) {
      (0, import_win_notify.notifyOfflineBacklog)(count);
    }
  }
  db.setSyncState("last_sync_time", String(Math.floor(Date.now() / 1e3)));
}
async function analyzeMail(ctx, mail, level, classifyReason) {
  const run = (async () => {
    try {
      const prompt = `你是芯片测试工程师的邮件助手。下面这封邮件被评为 ${level}（${classifyReason || "重要"}）。
用不超过60字的一句话告诉收件人：这封邮件要他做什么、或者为什么必须现在关注。直接输出这句话，不要任何前缀和引号。

发件人：${mail.senderName} <${mail.senderEmail}>
主题：${mail.subject}
正文前400字：${(mail.body || "").slice(0, 400)}`;
      const chunks = [];
      const stream = await ctx.llm.stream({
        messages: [{ role: "user", content: prompt }],
        temperature: 0
      });
      for await (const chunk of stream) {
        if (chunk.content) chunks.push(chunk.content);
      }
      const text = chunks.join("").replace(/^[\s"']+|[\s"']+$/g, "").trim();
      return text ? text.slice(0, 120) : null;
    } catch {
      return null;
    }
  })();
  return Promise.race([run, new Promise((resolve) => setTimeout(() => resolve(null), 2e4))]);
}
async function processNewMail(db, source, ctx, config, mail) {
  const result = (0, import_relevance.checkRelevance)({
    senderEmail: mail.senderEmail,
    subject: mail.subject,
    toRecipients: mail.toRecipients,
    ccRecipients: mail.ccRecipients
  }, db, config);
  let relevant = false;
  let needClassify = false;
  if (!result.needLLM) {
    relevant = result.relevant;
  } else {
    try {
      const prompt = `你是芯片测试工程师的邮件助手。判断这封邮件是否与ATE芯片测试工作相关。
只输出JSON：{"relevant":true,"reason":"xxx"}

发件人：${mail.senderName} <${mail.senderEmail}>
主题：${mail.subject}
正文前200字：${(mail.body || "").slice(0, 200)}`;
      const chunks = [];
      const stream = await ctx.llm.stream({
        messages: [{ role: "user", content: prompt }],
        temperature: 0
      });
      for await (const chunk of stream) {
        if (chunk.content) chunks.push(chunk.content);
      }
      const raw = chunks.join("");
      const match = raw.match(/\{[\s\S]*\}/);
      if (match) {
        const obj = JSON.parse(match[0]);
        relevant = obj.relevant === true;
        db.upsertSender(mail.senderEmail, mail.senderName, relevant ? 1 : 0, obj.reason || "", [mail.subject], 1);
      }
    } catch (err) {
      ctx.logger?.warn?.(`LLM 判断失败:`, err);
    }
  }
  if (!relevant) return;
  db.updateBody(mail.entryId, sanitize(mail.body || ""));
  const pre = (0, import_keyword.preClassify)(mail.subject, mail.body || "", config.p0Keywords, config.p1Keywords);
  if (pre) {
    db.updateClassification(mail.entryId, pre, "关键词命中", 1);
    if (pre === "P0" || pre === "P1") {
      const analysis = await analyzeMail(ctx, mail, pre);
      (0, import_win_notify.notifyImportant)(pre, { senderName: mail.senderName, subject: mail.subject, analysis });
    }
    return;
  }
  try {
    const prompt = `你是芯片测试工程师的邮件助手。对这封邮件分类分级。
P0=紧急（停线/停机/良率告警），P1=重要（测试报告/工单/评审），P2=普通。
只输出JSON：{"classification":"P1","reason":"xxx"}

主题：${mail.subject}
正文前200字：${(mail.body || "").slice(0, 200)}`;
    const chunks = [];
    const stream = await ctx.llm.stream({
      messages: [{ role: "user", content: prompt }],
      temperature: 0
    });
    for await (const chunk of stream) {
      if (chunk.content) chunks.push(chunk.content);
    }
    const raw = chunks.join("");
    const match = raw.match(/\{[\s\S]*\}/);
    if (match) {
      const obj = JSON.parse(match[0]);
      db.updateClassification(mail.entryId, obj.classification || "P2", obj.reason || "", 1);
      const cls = obj.classification === "P0" || obj.classification === "P1" ? obj.classification : null;
      if (cls) {
        const analysis = await analyzeMail(ctx, mail, cls, obj.reason);
        (0, import_win_notify.notifyImportant)(cls, { senderName: mail.senderName, subject: mail.subject, analysis: analysis || obj.reason });
      }
    }
  } catch (err) {
    ctx.logger?.warn?.(`LLM 分类失败:`, err);
  }
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  getSyncStatus,
  incrementalSync,
  initialSync,
  processNewMail
});
