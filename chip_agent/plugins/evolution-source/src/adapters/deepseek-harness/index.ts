/**
 * index.ts — EvolutionSource 插件入口
 * export name/inject/apply(ctx, config) — DSH Cordis 标准接口
 *
 * 职责：启动自进化采集器（延迟首扫 + 周期轮询），注册 evolution_scan 工具。
 * 路径链（与 main.cjs spawn env 对齐）：
 *   CHIP_HOME       = 根目录（profile patch 里 config.home 显式指向它）
 *   DSH_HOME        = CHIP_HOME/home  （技能目录 = home/skills）
 *   DSH_SESSION_ROOT= CHIP_HOME/sessions（会话日志根）
 * 数据落盘 = CHIP_HOME/data/evolution/（backend FastAPI 只读这些 JSON 出 API）。
 */
import * as path from 'path';
import { Collector } from '../../collector';
import { registerTools } from '../../tools';

export const name = 'evolution-source';
export const inject = ['tools'];

let scanTimer: any = null;

export function apply(ctx: any, config: any) {
  if (!config.enabled) {
    ctx.logger?.info?.('EvolutionSource: 已禁用');
    return;
  }

  const chipHome =
    config.home ||
    process.env.CHIP_HOME ||
    process.env.DSH_HOME ||
    process.env.USERPROFILE ||
    process.cwd();
  const dshHome = process.env.DSH_HOME || path.join(chipHome, 'home');
  const sessionRoot = process.env.DSH_SESSION_ROOT || path.join(chipHome, 'sessions');

  const collector = new Collector({
    chipHome,
    dshHome,
    sessionRoot,
    dataDir: path.join(chipHome, 'data', 'evolution'),
    skillsDir: path.join(dshHome, 'skills'),
    autoSkillThreshold: Number(config.autoSkillThreshold) || 3,
    logger: ctx.logger,
  });

  registerTools(ctx, collector);
  ctx.logger?.info?.(
    `EvolutionSource: 插件启动（sessions=${sessionRoot}，每 ${Number(config.scanIntervalMinutes) || 10} 分钟扫描）`,
  );

  // 启动延迟首扫：避开引擎启动高峰，也让状态文件有机会先落盘
  const firstTimer = setTimeout(() => {
    collector.scanOnce().catch((e) => ctx.logger?.error?.('EvolutionSource: 首扫失败:', e));
  }, 15 * 1000);
  firstTimer.unref?.();

  const intervalMs = (Number(config.scanIntervalMinutes) || 10) * 60 * 1000;
  scanTimer = setInterval(() => {
    collector.scanOnce().catch((e) => ctx.logger?.error?.('EvolutionSource: 定时扫描失败:', e));
  }, intervalMs);
  scanTimer.unref?.();

  ctx.on('dispose', () => {
    clearTimeout(firstTimer);
    clearInterval(scanTimer);
    scanTimer = null;
    ctx.logger?.info?.('EvolutionSource: 插件已卸载');
  });
}
