/**
 * tools.ts — 6 个 agent 工具注册
 */
import { MailDB } from './store/mail-db';
import { OutlookCOMSource } from './sources/outlook-com';
export declare function registerTools(ctx: any, db: MailDB, source: OutlookCOMSource): void;
