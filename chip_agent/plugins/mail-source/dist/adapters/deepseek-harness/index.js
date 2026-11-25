var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name2 in all)
    __defProp(target, name2, { get: all[name2], enumerable: true });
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
var index_exports = {};
__export(index_exports, {
  apply: () => apply,
  getMailSyncStatus: () => getMailSyncStatus,
  inject: () => inject,
  name: () => name
});
module.exports = __toCommonJS(index_exports);
var import_mail_db = require("../../store/mail-db");
var import_outlook_com = require("../../sources/outlook-com");
var import_initial_sync = require("../../sync/initial-sync");
var import_tools = require("../../tools");
var import_schedule = require("../../schedule");
const name = "mail-source";
const inject = ["llm", "tools"];
let db = null;
let source = null;
function logToFile(config2, msg) {
  try {
    const fsMod = require("fs");
    const pathMod = require("path");
    const home = config2?.home || process.env.DSH_HOME || process.env.HOME || process.env.USERPROFILE || ".";
    const dir = pathMod.join(home, "data", "mail");
    fsMod.mkdirSync(dir, { recursive: true });
    fsMod.appendFileSync(pathMod.join(dir, "briefing.log"), `[${new Date().toISOString()}] ${msg}\n`);
  } catch {
  }
}
function apply(ctx, config) {
  if (!config.enabled) {
    ctx.logger?.info?.("MailSource: 已禁用");
    return;
  }
  const dataDir = config.home || process.env.DSH_HOME || process.env.HOME || process.env.USERPROFILE || ".";
  db = new import_mail_db.MailDB(dataDir);
  source = new import_outlook_com.OutlookCOMSource();
  ctx.logger?.info?.("MailSource: 插件启动");
  (0, import_tools.registerTools)(ctx, db, source);
  try {
    (0, import_schedule.setupSchedule)(ctx, db, config);
  } catch (e) {
    ctx.logger?.warn?.("MailSource: 简报定时任务未启用:", e);
  }
  const isFirstTime = db.getSyncState("last_sync_time") === null;
  if (isFirstTime) {
    ctx.logger?.info?.("MailSource: 首次加载，开始拉取邮件...");
    (0, import_initial_sync.initialSync)(db, source, ctx, config).catch((err) => {
      logToFile(config, `首次拉取失败: ${err && err.message || err}`);
      ctx.logger?.error?.("MailSource: 首次拉取失败:", err);
    });
  } else {
    ctx.logger?.info?.("MailSource: 增量同步...");
    (0, import_initial_sync.incrementalSync)(db, source, ctx, config).catch((err) => {
      logToFile(config, `增量同步失败: ${err && err.message || err}`);
      ctx.logger?.error?.("MailSource: 增量同步失败:", err);
    });
  }
  if (source) {
    source.startWatch(async (mail) => {
      ctx.logger?.info?.(`MailSource: 新邮件 - ${mail.subject}`);
      const { MailRecord } = require("../../store/mail-db");
      const record = {
        message_id: mail.entryId,
        thread_id: mail.conversationId,
        source: "outlook",
        entry_id: mail.entryId,
        subject: mail.subject,
        sender_name: mail.senderName,
        sender_email: mail.senderEmail,
        received_at: mail.receivedTime,
        has_attachments: mail.hasAttachments,
        attachment_names: JSON.stringify(mail.attachmentNames || []),
        attachment_sizes: JSON.stringify([]),
        to_recipients: JSON.stringify(mail.toRecipients || []),
        cc_recipients: JSON.stringify(mail.ccRecipients || []),
        relevant: void 0,
        body: void 0,
        unread: mail.unread === void 0 ? null : mail.unread ? 1 : 0,
        last_modified: mail.receivedTime
      };
      if (db.insertMail(record)) {
        await (0, import_initial_sync.processNewMail)(db, source, ctx, config, mail);
      }
    });
    ctx.logger?.info?.("MailSource: 实时监听已启动");
    const refreshUnread = async () => {
      try {
        const today0 = /* @__PURE__ */ new Date();
        today0.setHours(0, 0, 0, 0);
        const entries = await source.unreadSync(today0);
        const changed = db.applyUnreadSnapshot(entries);
        if (changed > 0) ctx.logger?.info?.(`MailSource: 未读状态刷新 ${changed} 封`);
      } catch {
      }
    };
    refreshUnread();
    const unreadTimer = setInterval(refreshUnread, 10 * 60 * 1e3);
    unreadTimer.unref?.();
  }
  const syncTicker = async () => {
    try {
      await (0, import_initial_sync.incrementalSync)(db, source, ctx, config);
    } catch (err) {
      logToFile(config, `周期增量同步失败: ${err && err.message || err}`);
    }
  };
  const syncTimer = setInterval(syncTicker, 5 * 60 * 1e3);
  syncTimer.unref?.();
  ctx.on("dispose", () => {
    source?.stopWatch();
    db?.close();
    ctx.logger?.info?.("MailSource: 插件已卸载");
  });
}
function getMailSyncStatus() {
  return (0, import_initial_sync.getSyncStatus)();
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  apply,
  getMailSyncStatus,
  inject,
  name
});
