import { EventEmitter } from 'events';
export interface RawMail {
    entryId: string;
    subject: string;
    senderName: string;
    senderEmail: string;
    receivedTime: number;
    body?: string;
    hasAttachments: number;
    attachmentNames: string[];
    attachmentSizes?: number[];
    conversationId?: string;
    conversationIndex?: string;
    toRecipients: string[];
    ccRecipients: string[];
}
export declare class OutlookCOMSource extends EventEmitter {
    private watchProcess;
    count(since: Date): Promise<number>;
    fetch(since: Date, onProgress?: (done: number, total: number) => void): AsyncIterable<RawMail>;
    startWatch(onNewMail: (mail: RawMail) => void): void;
    stopWatch(): void;
    getDetail(entryId: string): Promise<RawMail>;
    sendReply(entryId: string, body: string): Promise<void>;
}
