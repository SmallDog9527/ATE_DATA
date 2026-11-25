/**
 * relevance.ts — 相关性判断链
 * 优先级：发件人画像 → 排除词 → 业务关键词 → 收件人位置 → LLM兜底
 */
import { MailDB } from '../store/mail-db';
import { hitsExclude } from './keyword';

export interface RelevanceResult {
  relevant: boolean;
  reason: string;
  needLLM: boolean;
}

export function checkRelevance(
  mail: {
    senderEmail: string;
    subject: string;
    toRecipients: string[];
    ccRecipients: string[];
  },
  db: MailDB,
  config: {
    p0Keywords: string[];
    p1Keywords: string[];
    excludeKeywords: string[];
    userEmail: string;
  }
): RelevanceResult {
  // ① 发件人在 senders 表中已标记
  const sender = db.getSender(mail.senderEmail);
  if (sender) {
    if (sender.relevant === 1) {
      return { relevant: true, reason: '发件人在白名单中', needLLM: false };
    }
    if (sender.relevant === 0) {
      return { relevant: false, reason: '发件人已标记无关', needLLM: false };
    }
  }

  // ② 主题命中排除关键词
  if (hitsExclude(mail.subject, config.excludeKeywords)) {
    return { relevant: false, reason: '命中排除关键词', needLLM: false };
  }

  // ③ 主题命中业务关键词（p0/p1）
  const text = (mail.subject || '').toLowerCase();
  const allBusinessKw = [...config.p0Keywords, ...config.p1Keywords];
  if (allBusinessKw.some(kw => text.includes(kw.toLowerCase()))) {
    return { relevant: true, reason: '命中业务关键词', needLLM: false };
  }

  // ④ 收件人位置判断 → 决定是否需要 LLM
  const userEmail = String(config.userEmail || '').toLowerCase();
  const isTo = userEmail ? mail.toRecipients.some(r => r.toLowerCase().includes(userEmail)) : false;
  
  // ⑤ 需要 LLM 判断
  return {
    relevant: false,
    reason: isTo ? '直接收件人，需LLM判断' : '抄送/群发，需LLM判断',
    needLLM: true,
  };
}
