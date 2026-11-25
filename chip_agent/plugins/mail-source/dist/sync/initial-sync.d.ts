/**
 * initial-sync.ts — 首次加载 + 增量同步
 */
import { MailDB } from '../store/mail-db';
import { OutlookCOMSource, RawMail } from '../sources/outlook-com';
export interface SyncStatus {
    total: number;
    done: number;
    phase: 'fetching' | 'sender_profiling' | 'classifying' | 'backfilling' | 'done';
    senderProfileTotal?: number;
    senderProfileDone?: number;
}
export declare function getSyncStatus(): SyncStatus;
export declare function initialSync(db: MailDB, source: OutlookCOMSource, ctx: any, config: any): Promise<void>;
export declare function incrementalSync(db: MailDB, source: OutlookCOMSource, ctx: any, config: any): Promise<void>;
export declare function processNewMail(db: MailDB, source: OutlookCOMSource, ctx: any, config: any, mail: RawMail): Promise<void>;
