/**
 * score.ts — 五维权重打分漏斗（发件人/收件人/项目/内容）
 * 规则能定级的直接定，只有边界带 [30,40) 才送 LLM（Gmail Priority Inbox 思路的懒版）
 * ponytail: 权重是拍脑袋常数，跑两周按右键改级数据再调；关键词权重学习未做，发件人反馈在 backend mail.py set-classification
 */
import { MailDB } from '../store/mail-db';
export type ScoreDecision = 'P0' | 'P1' | 'P2' | 'irrelevant' | 'llm';
export declare function scoreMail(mail: {
    subject?: string;
    senderEmail?: string;
    toRecipients?: string[];
    ccRecipients?: string[];
    body?: string;
}, db: MailDB, config?: {
    userAlias?: string;
    userEmail?: string;
    p0Keywords?: string[];
    p1Keywords?: string[];
    excludeKeywords?: string[];
}): {
    score: number;
    parts: {
        sender: number;
        recipient: number;
        project: number;
        content: number;
        callout: number;
    };
    decision: ScoreDecision;
};
/** 定级理由：带上分项明细，界面上能看到"为什么" */
export declare function scoreReason(s: {
    score: number;
    parts?: Record<string, number>;
}): string;
