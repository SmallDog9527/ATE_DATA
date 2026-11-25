/**
 * schedule.ts — 每日邮件日报调度（briefingHour 点后自动生成 + 系统通知）
 *
 * 为什么不用 @deepseek-ai/dsh-schedule：那是「会话级提醒」插件（agent/session 作用域，
 * after/at/every 记录走会话日志，配合 agent 工具用），**没有插件级 cron API**——
 * 旧代码 ctx.schedule?.create?.(cron, fn) 永远是 undefined。
 *
 * 这里用插件内自建的分钟级轮询，等价于一个「错过的 cron 开机补跑」：
 *  - 每 5 分钟检查一次：本地时间已过 briefingHour 且今天还没简报 → 生成
 *  - 幂等依据 = briefings 表当天是否已有记录（引擎/应用重启不会重复生成）
 *  - 引擎 08:00 没开机也没关系：当天第一次引擎在线即补上
 *  - 生成后弹系统通知提醒用户（正文在邮件页顶部「邮件日报」卡片里看）
 *
 * 2026-10-19 修复（简报一直没生成的原因排查）：
 *  1) briefingHour/owner 身份原来读 ctx.config——引擎里 ctx 上并没有这个属性，
 *     配置全部丢失（靠 || 8 兜底才没崩）；现在由适配器把插件 config 显式传进来。
 *  2) ctx.logger 在引擎的插件上下文里是哑的（可选链直接吞掉），任何失败都无迹可寻。
 *     现在关键路径全部写文件日志 data/mail/briefing.log，出错能看到完整堆栈。
 */
import { exec } from 'child_process';
import { MailDB } from './store/mail-db';
import { buildBriefing, localDate, debugLog } from './briefing';
import { detectUserAlias } from './identity';

/** 系统气泡通知（PowerShell 不弹黑窗） */
function notifyBriefing(mailCount: number, p0: number, p1: number, tasks: number): void {
  const parts = [`共 ${mailCount} 封`, `${p0} 封紧急`, `${p1} 封重要`, `${tasks} 个待办`].join(' · ');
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
  exec(psCmd, () => {});
}

export function setupSchedule(ctx: any, db: MailDB, config?: any) {
  // 配置优先级：适配器传入的插件 config（正确来源）> ctx.config（兜底）
  const cfg = config || ctx.config || {};
  const briefingHour = Number(cfg.briefingHour) || 8;
  const CHECK_INTERVAL_MS = 5 * 60 * 1000;

  debugLog(`日报轮询启动：briefingHour=${briefingHour} owner=${cfg.ownerName || '(未配置)'} alias=${cfg.userAlias || ''} llm服务=${ctx.llm ? '有' : '无'}`);

  // 2026-10-19：引擎刚启动时 halo 适配器可能还没注册完（首个 tick 早于 web banner），
  // 此时 LLM 失败若立刻落纯文本版，当天就永远不会再尝试 LLM 了。
  // 策略：LLM 失败先不落库（下个 tick 重试），最多等 3 次，之后必须落兜底版。
  const retry = { date: '', fails: 0 };

  const tick = async () => {
    try {
      const now = new Date();
      if (now.getHours() < briefingHour) return;      // 还没到点
      const today = localDate(now);
      const existing = db.getBriefing(today);
      const totalMails = db.countAll();
      // 2026-10-21 修复：开机时首个 tick 常抢在首次邮件同步完成前（实测差 9 秒），
      // 生成的简报只含同步前 stale 数据；而旧的「getBriefing 存在即 return」让这版空简报
      // 锁死一整天，之后到的新邮件永远进不了简报。
      // 改为：落库时记录邮件总数，tick 发现库里出现了新邮件就重新生成覆盖今天的简报。
      if (existing && existing.mail_count != null && totalMails <= existing.mail_count) return;   // 没有新邮件
      if (retry.date !== today) { retry.date = today; retry.fails = 0; }
      const attempt = retry.fails;                    // 0,1,2 → 仍禁止回退
      if (!existing) {
        debugLog(`tick：今天（${today}）还没有简报，开始生成（第 ${attempt + 1} 次尝试，${attempt < 3 ? 'LLM 失败可重试' : '本次必落库'}）…`);
      } else {
        debugLog(`tick：简报落库后又有新邮件（${existing.mail_count ?? '?'} → ${totalMails}），刷新今天的简报…`);
      }
      const t0 = Date.now();
      const r = await buildBriefing(db, ctx.llm ?? null, {
        logger: ctx.logger,
        owner: { name: cfg.ownerName, alias: cfg.userAlias || detectUserAlias(), email: cfg.userEmail, focus: cfg.briefingFocus },
        // 前 3 次 LLM 失败不落库等重试；已有简报是空版（0 封）时允许兜底覆盖——空版不如纯文本清单
        allowFallback: attempt >= 3 || (existing?.mail_count ?? 0) === 0,
      });
      db.saveBriefing(today, r.content, r.p0, r.p1, totalMails);
      debugLog(`简报已${existing ? '刷新' : '生成'}并落库：${r.mailCount} 封 / P0 ${r.p0} / P1 ${r.p1} / 任务 ${r.tasks} / ${r.usedLLM ? 'LLM总结' : '纯文本'} / 耗时 ${Date.now() - t0}ms`);
      // 通知：首次生成必报；刷新时只在紧急度上升或从空简报变有内容时再报，避免一天刷屏
      const shouldNotify = !existing
        || r.p0 > (existing.p0_count ?? 0) || r.p1 > (existing.p1_count ?? 0)
        || ((existing.mail_count ?? 0) === 0 && r.mailCount > 0);
      if (shouldNotify) notifyBriefing(r.mailCount, r.p0, r.p1, r.tasks);
      ctx.logger?.info?.(`MailSource: 每日日报已${existing ? '刷新' : '生成'}（${r.mailCount} 封 / P0 ${r.p0} / P1 ${r.p1}${r.usedLLM ? ' / LLM 总结' : ' / 纯文本回退'}）`);
    } catch (e: any) {
      retry.fails += 1;
      debugLog(`日报生成失败（第 ${retry.fails}/3 次等待，${retry.fails >= 3 ? '下个 tick 将落纯文本兜底' : '5 分钟后重试'}）: ` + ((e && (e.stack || e.message)) || e));
      ctx.logger?.warn?.('MailSource: 每日日报生成失败:', e);
    }
  };

  // 启动先查一次（引擎晚于 briefingHour 启动也能当天补上），再周期轮询
  tick();
  const timer = setInterval(tick, CHECK_INTERVAL_MS);
  // 定时器不阻止进程退出
  timer.unref?.();

  ctx.logger?.info?.(`MailSource: 日报轮询已启用（每天 ${briefingHour}:00 后首次在线时生成，有新邮件自动刷新，每 5 分钟检查）`);
}
