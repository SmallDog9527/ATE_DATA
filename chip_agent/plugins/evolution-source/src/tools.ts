/**
 * tools.ts — evolution_scan 工具注册
 *
 * 让 agent（和用户通过对话）能立即触发一次自进化扫描并拿到结果摘要。
 * output.schema 必须声明 string（dsh 用它校验 execute 返回值，声明 object 会报
 * INVALID_TOOL_OUTPUT——mail-source 插件踩过的坑）。
 */
import { Collector } from './collector';

const TOOL_OUTPUT = {
  schema: { type: 'string' },
  render: (_args: any, value: any) => [
    {
      type: 'text',
      text: typeof value === 'string' ? value : JSON.stringify(value),
    },
  ],
};

export function registerTools(ctx: any, collector: Collector) {
  ctx.tools?.register({
    name: 'evolution_scan',
    description:
      '立即执行一次自进化扫描：分析 dsh 会话日志，统计重复操作模式、记录用户纠正教训、' +
      '达到阈值时自动生成技能。平时由插件定时执行，需要即时查看最新统计时调用。',
    parameters: {
      type: 'object',
      properties: {},
    },
    output: TOOL_OUTPUT,
    async execute() {
      const r = await collector.scanOnce();
      if (r.error) return JSON.stringify({ ok: false, error: r.error }, null, 2);
      return JSON.stringify(
        {
          ok: true,
          扫描文件数: r.files_scanned,
          新事件数: r.events_new,
          结算轮次: r.turns_settled,
          新增教训: r.lessons_new,
          更新操作模式: r.ops_updated,
          自动技能使用: r.skill_uses,
          本次生成技能: r.skills_created,
          耗时毫秒: r.duration_ms,
        },
        null,
        2,
      );
    },
  });
}
