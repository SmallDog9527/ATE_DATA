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
var schedule_exports = {};
__export(schedule_exports, {
  setupSchedule: () => setupSchedule
});
module.exports = __toCommonJS(schedule_exports);
var import_child_process = require("child_process");
var import_briefing = require("./briefing");
var import_identity = require("./identity");
function notifyBriefing(mailCount, p0, p1, tasks) {
  const parts = [`共 ${mailCount} 封`, `${p0} 封紧急`, `${p1} 封重要`, `${tasks} 个待办`].join(" · ");
  const psCmd = `powershell.exe -NoProfile -Command "& {
    Add-Type -AssemblyName System.Windows.Forms
    $n = New-Object System.Windows.Forms.NotifyIcon
    $n.Icon = [System.Drawing.SystemIcons]::Information
    $n.Visible = $true
    $n.BalloonTipTitle = 'ChipAgent邮件日报已生成'
    $n.BalloonTipText = '${parts.replace(/'/g, "''")}——打开ChipAgent「邮件」页查看'
    $n.ShowBalloonTip(8000)
    Start-Sleep -Seconds 6
    $n.Dispose()
  }"`;
  (0, import_child_process.exec)(psCmd, () => {
  });
}
function setupSchedule(ctx, db, config) {
  const cfg = config || ctx.config || {};
  const briefingHour = Number(cfg.briefingHour) || 8;
  const CHECK_INTERVAL_MS = 5 * 60 * 1e3;
  (0, import_briefing.debugLog)(`日报轮询启动：briefingHour=${briefingHour} owner=${cfg.ownerName || "(未配置)"} alias=${cfg.userAlias || ""} llm服务=${ctx.llm ? "有" : "无"}`);
  const retry = { date: "", fails: 0 };
  const tick = async () => {
    try {
      const now = /* @__PURE__ */ new Date();
      if (now.getHours() < briefingHour) return;
      const today = (0, import_briefing.localDate)(now);
      const existing = db.getBriefing(today);
      const totalMails = db.countAll();
      if (existing && existing.mail_count != null && totalMails <= existing.mail_count) return;
      if (retry.date !== today) {
        retry.date = today;
        retry.fails = 0;
      }
      const attempt = retry.fails;
      if (!existing) {
        (0, import_briefing.debugLog)(`tick：今天（${today}）还没有简报，开始生成（第 ${attempt + 1} 次尝试，${attempt < 3 ? "LLM 失败可重试" : "本次必落库"}）…`);
      } else {
        (0, import_briefing.debugLog)(`tick：简报落库后又有新邮件（${existing.mail_count ?? "?"} → ${totalMails}），刷新今天的简报…`);
      }
      const t0 = Date.now();
      const r = await (0, import_briefing.buildBriefing)(db, ctx.llm ?? null, {
        logger: ctx.logger,
        owner: { name: cfg.ownerName, alias: cfg.userAlias || (0, import_identity.detectUserAlias)(), email: cfg.userEmail, focus: cfg.briefingFocus },
        // 前 3 次 LLM 失败不落库等重试；已有简报是空版（0 封）时允许兜底覆盖——空版不如纯文本清单
        allowFallback: attempt >= 3 || (existing?.mail_count ?? 0) === 0
      });
      db.saveBriefing(today, r.content, r.p0, r.p1, totalMails);
      (0, import_briefing.debugLog)(`简报已${existing ? "刷新" : "生成"}并落库：${r.mailCount} 封 / P0 ${r.p0} / P1 ${r.p1} / 任务 ${r.tasks} / ${r.usedLLM ? "LLM总结" : "纯文本"} / 耗时 ${Date.now() - t0}ms`);
      const shouldNotify = !existing || r.p0 > (existing.p0_count ?? 0) || r.p1 > (existing.p1_count ?? 0) || (existing.mail_count ?? 0) === 0 && r.mailCount > 0;
      if (shouldNotify) notifyBriefing(r.mailCount, r.p0, r.p1, r.tasks);
      ctx.logger?.info?.(`MailSource: 每日日报已${existing ? "刷新" : "生成"}（${r.mailCount} 封 / P0 ${r.p0} / P1 ${r.p1}${r.usedLLM ? " / LLM 总结" : " / 纯文本回退"}）`);
    } catch (e) {
      retry.fails += 1;
      (0, import_briefing.debugLog)(`日报生成失败（第 ${retry.fails}/3 次等待，${retry.fails >= 3 ? "下个 tick 将落纯文本兜底" : "5 分钟后重试"}）: ` + (e && (e.stack || e.message) || e));
      ctx.logger?.warn?.("MailSource: 每日日报生成失败:", e);
    }
  };
  tick();
  const timer = setInterval(tick, CHECK_INTERVAL_MS);
  timer.unref?.();
  ctx.logger?.info?.(`MailSource: 日报轮询已启用（每天 ${briefingHour}:00 后首次在线时生成，有新邮件自动刷新，每 5 分钟检查）`);
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  setupSchedule
});
