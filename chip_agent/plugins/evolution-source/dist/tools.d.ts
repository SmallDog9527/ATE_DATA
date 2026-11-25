/**
 * tools.ts — evolution_scan 工具注册
 *
 * 让 agent（和用户通过对话）能立即触发一次自进化扫描并拿到结果摘要。
 * output.schema 必须声明 string（dsh 用它校验 execute 返回值，声明 object 会报
 * INVALID_TOOL_OUTPUT——mail-source 插件踩过的坑）。
 */
import { Collector } from './collector';
export declare function registerTools(ctx: any, collector: Collector): void;
