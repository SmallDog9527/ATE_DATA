/**
 * briefing.ts — 每日邮件日报生成（LLM 总结）
 *
 * 用户要的形态：**把昨天的真实邮件内容发给大模型，让它写成一份人话总结**，
 * 而不是按 P0/P1 分级数个数（那版只有 "P0 0 封 / P1 0 封"，用户明确不要）。
 *
 * 时间窗：昨天 00:00 → 今天 00:00（本地时间）；昨天一封没有 → 回退最近 24 小时；
 * 还没有 → 直接出「没有新邮件」版本（不浪费 LLM 调用）。
 *
 * LLM 调用形态与 classify/llm-classify.ts 一致（ctx.llm.stream，生产已验证）。
 * LLM 失败/不可用 → 回退到纯文本清单，保证日报永不缺席。
 * 日期一律本地时间（toISOString 是 UTC，早上 8 点前会算成昨天）。
 */
import { MailDB } from './store/mail-db';
export declare function localDate(d?: Date): string;
export interface BriefingResult {
    content: string;
    p0: number;
    p1: number;
    tasks: number;
    mailCount: number;
    usedLLM: boolean;
}
/**
 * 生成（但不落库——落库由调用方决定 key 与时机）一份日报内容。
 * @param llm 引擎的 llm 服务（ctx.llm）；传 null/undefined 直接走纯文本
 * @param opts.owner 用户身份（name/alias/email/focus，来自插件配置）——发给 LLM 判断"与我相关"，
 *   否则它分不清点名罗工和群发抄送，把无关项目也塞进「需要处理」（用户明确反馈过）
 */
export declare function buildBriefing(db: MailDB, llm: any | null, opts?: {
    logger?: any;
    now?: Date;
    owner?: {
        name?: string;
        alias?: string;
        email?: string;
        focus?: string;
    };
}): Promise<BriefingResult>;
