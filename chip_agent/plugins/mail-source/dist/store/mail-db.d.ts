export interface MailRecord {
    message_id: string;
    thread_id?: string;
    source: 'outlook' | 'imap';
    entry_id: string;
    subject: string;
    sender_name: string;
    sender_email: string;
    received_at: number;
    has_attachments: number;
    attachment_names: string;
    attachment_sizes: string;
    to_recipients: string;
    cc_recipients: string;
    classification?: string;
    classification_reason?: string;
    relevant?: number;
    body?: string;
    last_modified: number;
}
export declare class MailDB {
    private db;
    constructor(dataDir: string);
    private init;
    insertMail(mail: MailRecord): boolean;
    updateBody(messageId: string, body: string): void;
    updateClassification(messageId: string, classification: string, reason: string, relevant: number): void;
    search(query: string, opts?: {
        from?: string;
        dateFrom?: number;
        dateTo?: number;
        classification?: string;
        limit?: number;
    }): any[];
    getByMessageId(messageId: string): any;
    getSyncState(key: string): string | null;
    setSyncState(key: string, value: string): void;
    getSender(email: string): any;
    upsertSender(email: string, name: string, relevant: number, reason: string, sampleSubjects: string[], mailCount: number): void;
    getUnprofiledSenders(): any[];
    getSenderSubjects(email: string, limit?: number): any[];
    createTask(messageId: string, title: string, description: string, priority: string, deadline?: string): void;
    listTasks(status?: string): any[];
    updateTaskStatus(id: number, status: string): void;
    getMailsByClassification(classification: string, since: number): any[];
    /** 时间窗内的全部邮件（日报用）：P0/P1 优先，其余按时间倒序 */
    getMailsBetween(since: number, until: number, limit?: number): any[];
    saveBriefing(date: string, content: string, p0Count: number, p1Count: number): void;
    getBriefing(date: string): any;
    countAll(): number;
    countRelevant(): number;
    close(): void;
}
