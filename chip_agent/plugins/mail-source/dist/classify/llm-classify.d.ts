/**
 * llm-classify.ts — LLM 批量分类（相关性 + P0/P1/P2 分级）
 */
import { MailDB } from '../store/mail-db';
export declare function llmClassifyBatch(db: MailDB, ctx: any, mails: Array<{
    message_id: string;
    subject: string;
    sender_email: string;
    body?: string;
}>, type: 'relevance' | 'classification'): Promise<void>;
