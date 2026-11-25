"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.inject = exports.name = void 0;
exports.apply = apply;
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
const path = __importStar(require("path"));
const collector_1 = require("../../collector");
const tools_1 = require("../../tools");
exports.name = 'evolution-source';
exports.inject = ['tools'];
let scanTimer = null;
function apply(ctx, config) {
    if (!config.enabled) {
        ctx.logger?.info?.('EvolutionSource: 已禁用');
        return;
    }
    const chipHome = config.home ||
        process.env.CHIP_HOME ||
        process.env.DSH_HOME ||
        process.env.USERPROFILE ||
        process.cwd();
    const dshHome = process.env.DSH_HOME || path.join(chipHome, 'home');
    const sessionRoot = process.env.DSH_SESSION_ROOT || path.join(chipHome, 'sessions');
    const collector = new collector_1.Collector({
        chipHome,
        dshHome,
        sessionRoot,
        dataDir: path.join(chipHome, 'data', 'evolution'),
        skillsDir: path.join(dshHome, 'skills'),
        autoSkillThreshold: Number(config.autoSkillThreshold) || 3,
        logger: ctx.logger,
    });
    (0, tools_1.registerTools)(ctx, collector);
    ctx.logger?.info?.(`EvolutionSource: 插件启动（sessions=${sessionRoot}，每 ${Number(config.scanIntervalMinutes) || 10} 分钟扫描）`);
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
