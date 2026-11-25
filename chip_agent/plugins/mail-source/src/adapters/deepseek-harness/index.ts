/**
 * index.ts — MailSource 插件入口
 * export name/inject/apply(ctx, config) — DSH Cordis 标准接口
 */
import { MailDB } from '../../store/mail-db';
import { OutlookCOMSource } from '../../sources/outlook-com';
import { initialSync, incrementalSync, processNewMail, getSyncStatus } from '../../sync/initial-sync';
import { registerTools } from '../../tools';
import { setupSchedule } from '../../schedule';

export const name = 'mail-source';
export const inject = ['llm', 'tools'];

let db: MailDB | null = null;
let source: OutlookCOMSource | null = null;

/**
 * 失败写 data/mail/briefing.log —— ctx.logger 在引擎插件上下文里是哑的（见 schedule.ts 注释），
 * 同步失败必须留痕，否则就是 10-26~11-02 那次：邮件冻结 7 天、无任何报错可查。
 */
function logToFile(config: any, msg: string) {
  try {
    const fsMod = require('fs');
    const pathMod = require('path');
    const home = config?.home || process.env.DSH_HOME || process.env.HOME || process.env.USERPROFILE || '.';
    const dir = pathMod.join(home, 'data', 'mail');
    fsMod.mkdirSync(dir, { recursive: true });
    fsMod.appendFileSync(pathMod.join(dir, 'briefing.log'), `[${new Date().toISOString()}] ${msg}\n`);
  } catch { /* 日志写不进就算了 */ }
}

export function apply(ctx: any, config: any) {
  if (!config.enabled) {
    ctx.logger?.info?.('MailSource: 已禁用');
    return;
  }

  // 初始化存储
  const dataDir = config.home || process.env.DSH_HOME || process.env.HOME || process.env.USERPROFILE || '.';
  db = new MailDB(dataDir);
  source = new OutlookCOMSource();

  ctx.logger?.info?.('MailSource: 插件启动');

  // 注册 6 个 agent 工具
  registerTools(ctx, db, source);

  // 设置 08:00 简报（schedule 服务可能不可用，容错处理）
  try {
    setupSchedule(ctx, db, config);
  } catch (e) {
    ctx.logger?.warn?.('MailSource: 简报定时任务未启用:', e);
  }

  // 首次加载 or 增量同步
  const isFirstTime = db.getSyncState('last_sync_time') === null;

  if (isFirstTime) {
    ctx.logger?.info?.('MailSource: 首次加载，开始拉取邮件...');
    initialSync(db, source, ctx, config).catch((err) => {
      logToFile(config, `首次拉取失败: ${err && err.message || err}`);
      ctx.logger?.error?.('MailSource: 首次拉取失败:', err);
    });
  } else {
    ctx.logger?.info?.('MailSource: 增量同步...');
    incrementalSync(db, source, ctx, config).catch((err) => {
      logToFile(config, `增量同步失败: ${err && err.message || err}`);
      ctx.logger?.error?.('MailSource: 增量同步失败:', err);
    });
  }

  // 启动实时监听
  if (source) {
    source.startWatch(async (mail) => {
      ctx.logger?.info?.(`MailSource: 新邮件 - ${mail.subject}`);

      // 写入数据库
      const { MailRecord } = require('../../store/mail-db');
      const record: any = {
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
        unread: mail.unread === undefined ? null : (mail.unread ? 1 : 0),
        last_modified: mail.receivedTime,
      };
      if (db!.insertMail(record)) {
        await processNewMail(db!, source!, ctx, config, mail);
      }
    });

    ctx.logger?.info?.('MailSource: 实时监听已启动');

    // 2026-10-26：周期刷新未读状态（用户在 Outlook 里读了邮件，本库 10 分钟内跟上）
    // 桥 unreadsync 只读今天窗口（轻量）；失败静默（Outlook 没开很正常）
    const refreshUnread = async () => {
      try {
        const today0 = new Date();
        today0.setHours(0, 0, 0, 0);
        const entries = await source!.unreadSync(today0);
        const changed = db!.applyUnreadSnapshot(entries);
        if (changed > 0) ctx.logger?.info?.(`MailSource: 未读状态刷新 ${changed} 封`);
      } catch { /* Outlook 未开/桥失败 → 静默，下轮再试 */ }
    };
    refreshUnread(); // 启动即刷一次
    const unreadTimer = setInterval(refreshUnread, 10 * 60 * 1000);
    unreadTimer.unref?.();
  }

  // 2026-11-02：周期增量同步兜底。
  // 冷启动竞速（ChipAgent先起、Outlook 后起）/ COM 忙等瞬时失败，启动那一次同步挂了
  // 就再也不补 → 邮件冻结数日。每 5 分钟补一次：无新邮件仅一次 count 查询（~1s）。
  const syncTicker = async () => {
    try {
      await incrementalSync(db!, source!, ctx, config);
    } catch (err: any) {
      logToFile(config, `周期增量同步失败: ${err && err.message || err}`);
    }
  };
  const syncTimer = setInterval(syncTicker, 5 * 60 * 1000);
  syncTimer.unref?.();

  // 暴露同步状态给后端
  ctx.on('dispose', () => {
    source?.stopWatch();
    db?.close();
    ctx.logger?.info?.('MailSource: 插件已卸载');
  });
}

// 导出同步状态查询（供后端 /api/mail/sync-status 调用）
export function getMailSyncStatus() {
  return getSyncStatus();
}
