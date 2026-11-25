var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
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
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
  // If the importer is in node compatibility mode or this is not an ESM
  // file that has been converted to a CommonJS file using a Babel-
  // compatible transform (i.e. "__esModule" has not been set), then set
  // "default" to the CommonJS "module.exports" for node compatibility.
  isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
  mod
));
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
var mail_db_exports = {};
__export(mail_db_exports, {
  MailDB: () => MailDB
});
module.exports = __toCommonJS(mail_db_exports);
var import_better_sqlite3 = __toESM(require("better-sqlite3"));
var import_path = require("path");
var import_fs = require("fs");
class MailDB {
  db;
  constructor(dataDir) {
    const mailDir = (0, import_path.join)(dataDir, "data", "mail");
    (0, import_fs.mkdirSync)(mailDir, { recursive: true });
    const dbPath = (0, import_path.join)(mailDir, "mail.db");
    this.db = new import_better_sqlite3.default(dbPath);
    this.db.pragma("journal_mode = WAL");
    this.db.pragma("busy_timeout = 5000");
    this.init();
  }
  init() {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY,
        message_id TEXT UNIQUE,
        thread_id TEXT,
        source TEXT,
        entry_id TEXT,
        subject TEXT,
        sender_name TEXT,
        sender_email TEXT,
        received_at INTEGER,
        has_attachments INTEGER,
        attachment_names TEXT,
        attachment_sizes TEXT,
        to_recipients TEXT,
        cc_recipients TEXT,
        classification TEXT,
        classification_reason TEXT,
        relevant INTEGER,
        body TEXT,
        pushed INTEGER DEFAULT 0,
        task_created INTEGER DEFAULT 0,
        last_modified INTEGER,
        created_at INTEGER
      );

      CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
        subject, body, content='messages', content_rowid='id'
      );

      CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        message_id TEXT,
        title TEXT,
        description TEXT,
        priority TEXT,
        status TEXT DEFAULT 'suggested',
        deadline TEXT,
        created_at INTEGER,
        confirmed_at INTEGER
      );

      CREATE TABLE IF NOT EXISTS sync_state (
        key TEXT PRIMARY KEY,
        value TEXT
      );

      CREATE TABLE IF NOT EXISTS senders (
        email TEXT PRIMARY KEY,
        name TEXT,
        relevant INTEGER,
        reason TEXT,
        sample_subjects TEXT,
        mail_count INTEGER,
        first_seen INTEGER,
        last_seen INTEGER,
        auto_learned INTEGER DEFAULT 0
      );

      CREATE TABLE IF NOT EXISTS briefings (
        id INTEGER PRIMARY KEY,
        date TEXT,
        content TEXT,
        p0_count INTEGER,
        p1_count INTEGER,
        mail_count INTEGER,
        created_at INTEGER
      );

      CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts(rowid, subject, body)
        VALUES (new.id, new.subject, COALESCE(new.body, ''));
      END;

      CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, subject, body)
        VALUES ('delete', old.id, old.subject, COALESCE(old.body, ''));
      END;

      CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, subject, body)
        VALUES ('delete', old.id, old.subject, COALESCE(old.body, ''));
        INSERT INTO messages_fts(rowid, subject, body)
        VALUES (new.id, new.subject, COALESCE(new.body, ''));
      END;
    `);
    try {
      this.db.exec("ALTER TABLE briefings ADD COLUMN mail_count INTEGER");
    } catch {
    }
    try {
      this.db.exec("ALTER TABLE messages ADD COLUMN unread INTEGER");
    } catch {
    }
  }
  insertMail(mail) {
    const existing = this.db.prepare("SELECT id FROM messages WHERE message_id = ?").get(mail.message_id);
    if (existing) return false;
    const now = Math.floor(Date.now() / 1e3);
    const result = this.db.prepare(`
      INSERT INTO messages (message_id, thread_id, source, entry_id, subject, sender_name,
        sender_email, received_at, has_attachments, attachment_names, attachment_sizes,
        to_recipients, cc_recipients, classification, classification_reason, relevant,
        body, unread, last_modified, created_at)
      VALUES (@message_id, @thread_id, @source, @entry_id, @subject, @sender_name,
        @sender_email, @received_at, @has_attachments, @attachment_names, @attachment_sizes,
        @to_recipients, @cc_recipients, @classification, @classification_reason, @relevant,
        @body, @unread, @last_modified, @created_at)
    `).run({ thread_id: null, classification: null, classification_reason: null, relevant: null, body: null, unread: null, ...mail, created_at: now });
    return result.changes > 0;
  }
  updateBody(messageId, body) {
    this.db.prepare("UPDATE messages SET body = ? WHERE message_id = ?").run(body, messageId);
  }
  updateClassification(messageId, classification, reason, relevant) {
    this.db.prepare("UPDATE messages SET classification = ?, classification_reason = ?, relevant = ? WHERE message_id = ?").run(classification, reason, relevant, messageId);
  }
  /** 批量刷新未读状态（unreadsync 快照）：只更新库里已存在的邮件，单事务。
   * 2026-10-26 改：仅补 unread IS NULL 的未知行——本地已读/未读状态为准，
   * 不再被 Outlook 快照翻回（用户在 ChipAgent 看完但 Outlook 未读时不反复弹）。 */
  applyUnreadSnapshot(entries) {
    if (!entries.length) return 0;
    const stmt = this.db.prepare("UPDATE messages SET unread = ? WHERE entry_id = ? AND unread IS NULL");
    let changed = 0;
    const tx = this.db.transaction((list) => {
      for (const e of list) {
        const r = stmt.run(e.unread ? 1 : 0, e.entryId);
        changed += r.changes;
      }
    });
    tx(entries);
    return changed;
  }
  /** 标记已读（本地库立即生效；Outlook 侧由调用方走桥 markread） */
  markReadByEntry(entryId) {
    this.db.prepare("UPDATE messages SET unread = 0 WHERE entry_id = ?").run(entryId);
  }
  search(query, opts = {}) {
    const limit = opts.limit || 20;
    let extra = "";
    const params = [];
    if (opts.from) {
      extra += " AND (m.sender_email LIKE ? OR m.sender_name LIKE ?)";
      params.push(`%${opts.from}%`, `%${opts.from}%`);
    }
    if (opts.dateFrom) {
      extra += " AND m.received_at >= ?";
      params.push(opts.dateFrom);
    }
    if (opts.dateTo) {
      extra += " AND m.received_at <= ?";
      params.push(opts.dateTo);
    }
    if (opts.classification) {
      extra += " AND m.classification = ?";
      params.push(opts.classification);
    }
    const q = String(query || "").trim();
    let rows = [];
    if (q && q !== "*") {
      try {
        rows = this.db.prepare(`SELECT m.* FROM messages_fts fts
          JOIN messages m ON m.id = fts.rowid
          WHERE messages_fts MATCH ?${extra}
          ORDER BY m.received_at DESC LIMIT ?`).all(q, ...params, limit);
      } catch {
      }
    }
    if (rows.length === 0) {
      const likeQ = q && q !== "*" ? `%${q}%` : "%";
      rows = this.db.prepare(`SELECT m.* FROM messages m
        WHERE (m.subject LIKE ? OR COALESCE(m.body, '') LIKE ? OR m.sender_name LIKE ? OR m.sender_email LIKE ?)${extra}
        ORDER BY m.received_at DESC LIMIT ?`).all(likeQ, likeQ, likeQ, likeQ, ...params, limit);
    }
    return rows;
  }
  getByMessageId(messageId) {
    return this.db.prepare("SELECT * FROM messages WHERE message_id = ?").get(messageId);
  }
  getSyncState(key) {
    const row = this.db.prepare("SELECT value FROM sync_state WHERE key = ?").get(key);
    return row ? row.value : null;
  }
  setSyncState(key, value) {
    this.db.prepare("INSERT OR REPLACE INTO sync_state (key, value) VALUES (?, ?)").run(key, value);
  }
  getSender(email) {
    return this.db.prepare("SELECT * FROM senders WHERE email = ?").get(email);
  }
  upsertSender(email, name, relevant, reason, sampleSubjects, mailCount) {
    const now = Math.floor(Date.now() / 1e3);
    this.db.prepare(`
      INSERT INTO senders (email, name, relevant, reason, sample_subjects, mail_count, first_seen, last_seen)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(email) DO UPDATE SET
        relevant = excluded.relevant, reason = excluded.reason,
        sample_subjects = excluded.sample_subjects, mail_count = excluded.mail_count,
        last_seen = excluded.last_seen
    `).run(email, name, relevant, reason, JSON.stringify(sampleSubjects), mailCount, now, now);
  }
  getUnprofiledSenders() {
    return this.db.prepare("SELECT DISTINCT sender_email, sender_name FROM messages WHERE sender_email NOT IN (SELECT email FROM senders)").all();
  }
  getSenderSubjects(email, limit = 2) {
    return this.db.prepare("SELECT subject, body FROM messages WHERE sender_email = ? ORDER BY received_at DESC LIMIT ?").all(email, limit);
  }
  createTask(messageId, title, description, priority, deadline) {
    const now = Math.floor(Date.now() / 1e3);
    this.db.prepare("INSERT INTO tasks (message_id, title, description, priority, deadline, created_at) VALUES (?, ?, ?, ?, ?, ?)").run(messageId, title, description, priority, deadline || null, now);
    this.db.prepare("UPDATE messages SET task_created = 1 WHERE message_id = ?").run(messageId);
  }
  listTasks(status) {
    if (status) {
      return this.db.prepare("SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC").all(status);
    }
    return this.db.prepare("SELECT * FROM tasks ORDER BY created_at DESC").all();
  }
  updateTaskStatus(id, status) {
    const now = Math.floor(Date.now() / 1e3);
    this.db.prepare("UPDATE tasks SET status = ?, confirmed_at = ? WHERE id = ?").run(status, now, id);
  }
  getMailsByClassification(classification, since) {
    return this.db.prepare("SELECT * FROM messages WHERE classification = ? AND received_at >= ? ORDER BY received_at DESC").all(classification, since);
  }
  /** 时间窗内的全部邮件（日报用）：P0/P1 优先，其余按时间倒序 */
  getMailsBetween(since, until, limit = 200) {
    return this.db.prepare(
      `SELECT * FROM messages WHERE received_at >= ? AND received_at < ?
       ORDER BY CASE classification WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, received_at DESC
       LIMIT ?`
    ).all(since, until, limit);
  }
  /** 2026-10-21：按天覆盖（一天只留最新一行）——刷新时替换旧简报而不是追加 */
  saveBriefing(date, content, p0Count, p1Count, mailCount) {
    const now = Math.floor(Date.now() / 1e3);
    this.db.prepare("DELETE FROM briefings WHERE date = ?").run(date);
    this.db.prepare("INSERT INTO briefings (date, content, p0_count, p1_count, mail_count, created_at) VALUES (?, ?, ?, ?, ?, ?)").run(date, content, p0Count, p1Count, mailCount ?? null, now);
  }
  getBriefing(date) {
    return this.db.prepare("SELECT * FROM briefings WHERE date = ? ORDER BY created_at DESC LIMIT 1").get(date);
  }
  countAll() {
    return this.db.prepare("SELECT COUNT(*) as c FROM messages").get().c;
  }
  countRelevant() {
    return this.db.prepare("SELECT COUNT(*) as c FROM messages WHERE relevant = 1").get().c;
  }
  close() {
    this.db.close();
  }
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  MailDB
});
