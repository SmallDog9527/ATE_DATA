"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.inject = exports.name = void 0;
exports.apply = apply;
exports.getMailSyncStatus = getMailSyncStatus;
/**
 * index.ts — MailSource 插件入口
 * export name/inject/apply(ctx, config) — DSH Cordis 标准接口
 */
const mail_db_1 = require("../../src/store/mail-db");
const outlook_com_1 = require("../../src/sources/outlook-com");
const initial_sync_1 = require("../../src/sync/initial-sync");
const tools_1 = require("../../src/tools");
const schedule_1 = require("../../src/schedule");
exports.name = 'mail-source';
exports.inject = ['llm', 'tools', 'schedule'];
let db = null;
let source = null;
function apply(ctx, config) {
    if (!config.enabled) {
        ctx.logger?.info?.('MailSource: 已禁用');
        return;
    }
    // 初始化存储
    const dataDir = config.home || process.env.HOME || process.env.USERPROFILE || '.';
    db = new mail_db_1.MailDB(dataDir);
    source = new outlook_com_1.OutlookCOMSource();
    ctx.logger?.info?.('MailSource: 插件启动');
    // 注册 6 个 agent 工具
    (0, tools_1.registerTools)(ctx, db, source);
    // 设置 08:00 简报
    (0, schedule_1.setupSchedule)(ctx, db);
    // 首次加载 or 增量同步
    const isFirstTime = db.getSyncState('last_sync_time') === null;
    if (isFirstTime) {
        ctx.logger?.info?.('MailSource: 首次加载，开始拉取邮件...');
        (0, initial_sync_1.initialSync)(db, source, ctx, config).catch((err) => {
            ctx.logger?.error?.('MailSource: 首次拉取失败:', err);
        });
    }
    else {
        ctx.logger?.info?.('MailSource: 增量同步...');
        (0, initial_sync_1.incrementalSync)(db, source, ctx, config).catch((err) => {
            ctx.logger?.error?.('MailSource: 增量同步失败:', err);
        });
        // ponytail: 补分类挂在增量路径——否则非首次启动永不给积压邮件打分
        (0, initial_sync_1.catchUpClassify)(db, ctx, config).catch((err) => {
            ctx.logger?.error?.('MailSource: 补分类失败:', err);
        });
    }
    // 启动实时监听
    if (source) {
        source.startWatch(async (mail) => {
            ctx.logger?.info?.(`MailSource: 新邮件 - ${mail.subject}`);
            // 写入数据库
            const { MailRecord } = require('../../src/store/mail-db');
            const record = {
                message_id: mail.entryId,
                thread_id: mail.conversationId,
                source: 'outlook',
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
                relevant: undefined,
                body: undefined,
                last_modified: mail.receivedTime,
            };
            if (db.insertMail(record)) {
                await (0, initial_sync_1.processNewMail)(db, source, ctx, config, mail);
            }
        });
        ctx.logger?.info?.('MailSource: 实时监听已启动');
    }
    // 暴露同步状态给后端
    ctx.on('dispose', () => {
        source?.stopWatch();
        db?.close();
        ctx.logger?.info?.('MailSource: 插件已卸载');
    });
}
// 导出同步状态查询（供后端 /api/mail/sync-status 调用）
function getMailSyncStatus() {
    return (0, initial_sync_1.getSyncStatus)();
}
