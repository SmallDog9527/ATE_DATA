/**
 * sender-bootstrap.ts — 首次发件人画像建表
 * 按发件人维度分组，每个取代表性邮件，批量交 LLM 判断
 */
import { MailDB } from '../store/mail-db';
export declare function bootstrapSenders(db: MailDB, ctx: any, onProgress?: (done: number, total: number) => void): Promise<void>;
