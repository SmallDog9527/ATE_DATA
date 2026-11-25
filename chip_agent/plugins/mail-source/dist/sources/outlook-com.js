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
var outlook_com_exports = {};
__export(outlook_com_exports, {
  OutlookCOMSource: () => OutlookCOMSource
});
module.exports = __toCommonJS(outlook_com_exports);
var import_child_process = require("child_process");
var import_path = require("path");
var import_events = require("events");
const PS_SCRIPT = (0, import_path.join)(__dirname, "..", "..", "scripts", "outlook-bridge.ps1");
function runPowerShell(args) {
  if (process.platform !== "win32") {
    return Promise.resolve({ stdout: '{"total":0}', stderr: "" });
  }
  return new Promise((resolve, reject) => {
    const ps = (0, import_child_process.spawn)("powershell.exe", [
      "-NoProfile",
      "-NonInteractive",
      "-ExecutionPolicy",
      "Bypass",
      "-File",
      PS_SCRIPT,
      ...args
    ], { windowsHide: true });
    let stdout = "", stderr = "";
    ps.on("error", (err) => reject(err));
    ps.stdout.on("data", (d) => stdout += d);
    ps.stderr.on("data", (d) => stderr += d);
    ps.on("close", (code) => {
      if (code === 0) resolve({ stdout, stderr });
      else reject(new Error(`PowerShell exited ${code}: ${stderr}`));
    });
  });
}
class OutlookCOMSource extends import_events.EventEmitter {
  watchProcess = null;
  async count(since) {
    const { stdout } = await runPowerShell(["-Mode", "count", "-SinceDate", since.toISOString()]);
    const parsed = JSON.parse(stdout.trim());
    if (parsed.error) throw new Error(parsed.error);
    return parsed.total || 0;
  }
  async *fetch(since, onProgress) {
    const total = await this.count(since);
    let done = 0;
    const batchSize = 50;
    for (let offset = 0; offset < total; offset += batchSize) {
      const { stdout } = await runPowerShell([
        "-Mode",
        "fetch",
        "-SinceDate",
        since.toISOString(),
        "-BatchSize",
        String(batchSize),
        "-Offset",
        String(offset)
      ]);
      const lines = stdout.trim().split("\n").filter((l) => l.trim());
      for (const line of lines) {
        try {
          const obj = JSON.parse(line);
          if (obj.error) {
            console.error("PS error:", obj.error);
            continue;
          }
          done++;
          if (onProgress) onProgress(done, total);
          yield {
            entryId: obj.entryId,
            subject: obj.subject || "",
            senderName: obj.senderName || "",
            senderEmail: obj.senderEmail || "",
            receivedTime: obj.receivedTime || 0,
            body: obj.body,
            unread: !!obj.unread,
            hasAttachments: obj.hasAttachments || 0,
            attachmentNames: obj.attachmentNames || [],
            attachmentSizes: obj.attachmentSizes || [],
            conversationId: obj.conversationId,
            conversationIndex: obj.conversationIndex,
            toRecipients: obj.toRecipients || [],
            ccRecipients: obj.ccRecipients || []
          };
        } catch {
        }
      }
    }
  }
  startWatch(onNewMail) {
    if (process.platform !== "win32") {
      return;
    }
    this.watchProcess = (0, import_child_process.spawn)("powershell.exe", [
      "-NoProfile",
      "-NonInteractive",
      "-ExecutionPolicy",
      "Bypass",
      "-File",
      PS_SCRIPT,
      "-Mode",
      "watch"
    ], { windowsHide: true });
    let buffer = "";
    this.watchProcess.stdout?.on("data", (data) => {
      buffer += data.toString();
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const obj = JSON.parse(line);
          if (obj.event === "newmail" && !obj.error) {
            onNewMail({
              entryId: obj.entryId,
              subject: obj.subject || "",
              senderName: obj.senderName || "",
              senderEmail: obj.senderEmail || "",
              receivedTime: obj.receivedTime || 0,
              body: obj.body,
              unread: !!obj.unread,
              hasAttachments: obj.hasAttachments || 0,
              attachmentNames: obj.attachmentNames || [],
              conversationId: obj.conversationId,
              toRecipients: obj.toRecipients || [],
              ccRecipients: obj.ccRecipients || []
            });
          }
        } catch {
        }
      }
    });
    this.watchProcess.on("error", (err) => {
      console.error("Outlook watch error:", err.message);
      this.emit("error", err);
    });
  }
  stopWatch() {
    if (this.watchProcess) {
      this.watchProcess.kill();
      this.watchProcess = null;
    }
  }
  async getDetail(entryId) {
    const { stdout } = await runPowerShell(["-Mode", "detail", "-EntryId", entryId]);
    const obj = JSON.parse(stdout.trim());
    if (obj.error) throw new Error(obj.error);
    return {
      entryId: obj.entryId,
      subject: obj.subject || "",
      senderName: obj.senderName || "",
      senderEmail: obj.senderEmail || "",
      receivedTime: obj.receivedTime || 0,
      body: obj.body || "",
      unread: !!obj.unread,
      hasAttachments: obj.hasAttachments || 0,
      attachmentNames: obj.attachmentNames || [],
      toRecipients: [],
      ccRecipients: []
    };
  }
  /** 批量刷新未读状态：返回窗口内 {entryId, unread} 列表（桥 -Mode unreadsync） */
  async unreadSync(since) {
    const args = ["-Mode", "unreadsync"];
    if (since) args.push("-SinceDate", since.toISOString());
    const { stdout } = await runPowerShell(args);
    const out = [];
    for (const line of stdout.trim().split("\n")) {
      if (!line.trim()) continue;
      try {
        const obj = JSON.parse(line);
        if (obj.entryId && !obj.error) out.push({ entryId: obj.entryId, unread: !!obj.unread });
      } catch {
      }
    }
    return out;
  }
  /** 标记已读：PA 直写 UnRead=false（免弹窗路径，不碰地址簿） */
  async markRead(entryId) {
    const { stdout } = await runPowerShell(["-Mode", "markread", "-EntryId", entryId]);
    try {
      const obj = JSON.parse(stdout.trim());
      return !obj.error;
    } catch {
      return false;
    }
  }
  async sendReply(entryId, body) {
    const { stdout } = await runPowerShell(["-Mode", "send", "-EntryId", entryId, body]);
    const obj = JSON.parse(stdout.trim());
    if (obj.error) throw new Error(obj.error);
  }
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  OutlookCOMSource
});
