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
var briefing_exports = {};
__export(briefing_exports, {
  buildBriefing: () => buildBriefing,
  debugLog: () => debugLog,
  localDate: () => localDate
});
module.exports = __toCommonJS(briefing_exports);
var fs = __toESM(require("fs"));
var path = __toESM(require("path"));
const DEBUG_LOG = path.join(
  process.env.CHIP_HOME || "D:/ChipAgent",
  "data",
  "mail",
  "briefing.log"
);
function debugLog(msg) {
  try {
    fs.mkdirSync(path.dirname(DEBUG_LOG), { recursive: true });
    fs.appendFileSync(DEBUG_LOG, `[${(/* @__PURE__ */ new Date()).toISOString()}] ${msg}
`, "utf8");
  } catch {
  }
}
function localDate(d = /* @__PURE__ */ new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function digestItem(m) {
  const body = String(m.body || "").replace(/\s+/g, " ").trim();
  const to = String(m.to_recipients || "").replace(/\s+/g, " ").trim().slice(0, 80);
  const cc = String(m.cc_recipients || "").replace(/\s+/g, " ").trim().slice(0, 60);
  return {
    时间: m.received_at ? new Date(m.received_at * 1e3).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "",
    发件人: m.sender_name || m.sender_email || "",
    ...to ? { 收件人: to } : {},
    ...cc ? { 抄送: cc } : {},
    主题: m.subject || "(无主题)",
    分级: m.classification || "未分级",
    正文摘录: body ? body.slice(0, 240) : "(无正文)"
  };
}
function plainSummary(dateStr, mails, tasks) {
  const p0 = mails.filter((m) => m.classification === "P0");
  const p1 = mails.filter((m) => m.classification === "P1");
  return [
    `## 邮件日报 ${dateStr}`,
    ``,
    `共收到 ${mails.length} 封邮件。`,
    ``,
    `### P0 紧急 (${p0.length} 封)`,
    ...p0.length ? p0.map((m) => `- ${m.subject} — ${m.sender_name}`) : ["- 无"],
    ``,
    `### P1 重要 (${p1.length} 封)`,
    ...p1.length ? p1.map((m) => `- ${m.subject} — ${m.sender_name}`) : ["- 无"],
    ``,
    `### 待办任务 (${tasks.length} 个)`,
    ...tasks.length ? tasks.map((t) => `- [${t.priority}] ${t.title}`) : ["- 无"]
  ].join("\n");
}
async function buildBriefing(db, llm, opts) {
  const now = opts?.now ?? /* @__PURE__ */ new Date();
  const logger = opts?.logger;
  const owner = opts?.owner ?? {};
  const dayStart = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 1e3;
  const y = new Date(now);
  y.setDate(y.getDate() - 1);
  const yStart = Math.floor(dayStart(y));
  const tStart = Math.floor(dayStart(now));
  let mails = db.getMailsBetween(yStart, tStart);
  let windowLabel = `${localDate(y)}（昨天）`;
  if (mails.length === 0) {
    mails = db.getMailsBetween(tStart - 86400, Math.floor(now.getTime() / 1e3) + 60);
    windowLabel = "最近 24 小时";
  }
  const tasks = db.listTasks("confirmed");
  const p0 = mails.filter((m) => m.classification === "P0");
  const p1 = mails.filter((m) => m.classification === "P1");
  if (mails.length === 0) {
    return {
      content: `## 邮件日报 ${localDate(now)}

${windowLabel}没有收到新邮件，一切安静。

### 待办任务 (${tasks.length} 个)
${tasks.length ? tasks.map((t) => `- [${t.priority}] ${t.title}`).join("\n") : "- 无"}`,
      p0: 0,
      p1: 0,
      tasks: tasks.length,
      mailCount: 0,
      usedLLM: false
    };
  }
  const digest = mails.slice(0, 40).map(digestItem);
  let content = "";
  let usedLLM = false;
  let llmError = null;
  if (llm?.stream) {
    try {
      debugLog(`buildBriefing：走 LLM 总结（${mails.length} 封材料，窗口=${windowLabel}）`);
      const ownerName = owner.name || owner.alias || "用户";
      const identity = [owner.alias, owner.email].filter(Boolean).join(" / ");
      const focusLine = owner.focus ? `
用户补充说明（判断相关性时优先参考）：${owner.focus}
` : "";
      const prompt = `你是芯片测试工程师 ${ownerName}${identity ? `（账号/邮箱 ${identity}）` : ""} 的邮件助手。以下是${windowLabel}收到的 ${mails.length} 封邮件原始信息，请据此写一份简洁的中文日报，要求：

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

待办任务（已确认，${tasks.length} 个）：${tasks.map((t) => t.title).join("；") || "无"}`;
      const LLM_TIMEOUT_MS = 180 * 1e3;
      const collect = async () => {
        const provider = String(process.env.CHIP_LLM_PROVIDER || "halo");
        const model = String(process.env.CHIP_LLM_MODEL || "glm-5.2");
        const { randomUUID } = await import("node:crypto");
        const chunks = [];
        const stream = await llm.stream({
          provider,
          model,
          messages: [{
            id: randomUUID(),
            role: "user",
            content: [{ type: "text", text: prompt }],
            source: { kind: "plugin", plugin: "mail-source" }
          }],
          temperature: 0.3,
          maxTokens: 2048
        });
        let finishKind = "";
        let finishMsg = "";
        for await (const chunk of stream) {
          if (chunk.type === "text-delta" && chunk.text) chunks.push(chunk.text);
          else if (chunk.type === "finish") {
            const r = chunk.reason;
            finishKind = String(r?.kind ?? r ?? "");
            finishMsg = r?.failure?.message ? String(r.failure.message) : "";
          }
        }
        if (finishKind === "error") {
          throw new Error("LLM 流式调用失败: " + (finishMsg || finishKind));
        }
        return chunks.join("").trim();
      };
      content = await Promise.race([
        collect(),
        new Promise(
          (_, rej) => setTimeout(() => rej(new Error("LLM 总结超时（180s），回退纯文本")), LLM_TIMEOUT_MS)
        )
      ]);
      if (!content) throw new Error("LLM 返回为空");
      usedLLM = true;
    } catch (e) {
      llmError = e;
      debugLog("LLM 总结失败: " + (e && (e.stack || e.message) || e));
      logger?.warn?.("MailSource: 日报 LLM 总结失败，回退纯文本:", e?.message || e);
      content = "";
    }
  }
  if (!content) {
    if (opts?.allowFallback === false) {
      throw llmError || new Error("LLM 不可用且 allowFallback=false");
    }
    content = plainSummary(localDate(now), mails, tasks);
  }
  return { content, p0: p0.length, p1: p1.length, tasks: tasks.length, mailCount: mails.length, usedLLM };
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  buildBriefing,
  debugLog,
  localDate
});
