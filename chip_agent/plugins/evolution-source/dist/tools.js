"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.registerTools = registerTools;
const TOOL_OUTPUT = {
    schema: { type: 'string' },
    render: (_args, value) => [
        {
            type: 'text',
            text: typeof value === 'string' ? value : JSON.stringify(value),
        },
    ],
};
function registerTools(ctx, collector) {
    ctx.tools?.register({
        name: 'evolution_scan',
        description: '立即执行一次自进化扫描：分析 dsh 会话日志，统计重复操作模式、记录用户纠正教训、' +
            '达到阈值时自动生成技能。平时由插件定时执行，需要即时查看最新统计时调用。',
        parameters: {
            type: 'object',
            properties: {},
        },
        output: TOOL_OUTPUT,
        async execute() {
            const r = await collector.scanOnce();
            if (r.error)
                return JSON.stringify({ ok: false, error: r.error }, null, 2);
            return JSON.stringify({
                ok: true,
                扫描文件数: r.files_scanned,
                新事件数: r.events_new,
                结算轮次: r.turns_settled,
                新增教训: r.lessons_new,
                更新操作模式: r.ops_updated,
                自动技能使用: r.skill_uses,
                本次生成技能: r.skills_created,
                耗时毫秒: r.duration_ms,
            }, null, 2);
        },
    });
}
