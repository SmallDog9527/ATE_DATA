/**
 * relevance.ts — 相关性判断链
 * 优先级：发件人画像 → 排除词 → 业务关键词 → 收件人位置 → LLM兜底
 */
import { MailDB } from '../store/mail-db';
export interface RelevanceResult {
    relevant: boolean;
    reason: string;
    needLLM: boolean;
}
export declare function checkRelevance(mail: {
    senderEmail: string;
    subject: string;
    toRecipients: string[];
    ccRecipients: string[];
}, db: MailDB, config: {
    p0Keywords: string[];
    p1Keywords: string[];
    excludeKeywords: string[];
    userEmail: string;
}): RelevanceResult;
