/**
 * score.ts — 五维权重打分漏斗（发件人/收件人/项目/内容）
 * 规则能定级的直接定，只有边界带 [30,40) 才送 LLM（Gmail Priority Inbox 思路的懒版）
 * ponytail: 权重是拍脑袋常数，跑两周按右键改级数据再调；关键词权重学习未做，发件人反馈在 backend mail.py set-classification
 */
import { MailDB } from '../store/mail-db';

const NOISE_WORDS = ['周报', '日报', '通知', '培训', '订阅', 'timesheet', 'newsletter', '公告', '团建', '满意度'];
// 邮箱别名尾段 → 姓氏（良率通知正文会点名"罗工"这种工位称呼，点名谁邮件就是谁的）
const SURNAME_MAP: Record<string, string> = { luo: '罗', zhang: '张', wang: '王', li: '李', chen: '陈', liu: '刘', yang: '杨', huang: '黄', zhao: '赵', wu: '吴', zhou: '周', xu: '徐', sun: '孙', ma: '马', zhu: '朱', hu: '胡', guo: '郭', he: '何', gao: '高', lin: '林', zheng: '郑', xie: '谢', tang: '唐', cao: '曹', deng: '邓', feng: '冯', han: '韩', zeng: '曾', peng: '彭', xiao: '肖', tian: '田', dong: '董', yu: '于', su: '苏', lu: '卢', jiang: '蒋', cai: '蔡', jia: '贾', ding: '丁', shen: '沈', ren: '任' };
function aliasToSurname(alias: string): string {
  const last = String(alias || '').split('@')[0].split('.').pop()!.trim().toLowerCase();
  return SURNAME_MAP[last] || '';
}
// 项目维度：批次号（如 HL85416ASC01Q1 / HL6111R），只认"我的项目"（data/data/projects/*/project.yaml 的 name/chips + 目录名）
const BATCH_RE = /[A-Z]{2,6}\d{4,}[A-Z0-9-]*/g;
let projectCodes: Set<string> | null = null;
let projectCodesAt = 0;
const PROJECT_TTL = 60000; // ponytail: 60秒过期，新建项目 1 分钟内自动参与打分，无需重启ChipAgent

function getProjectCodes(): Set<string> {
  if (projectCodes && Date.now() - projectCodesAt < PROJECT_TTL) return projectCodes;
  projectCodes = new Set<string>();
  projectCodesAt = Date.now();
  // ponytail: 不用历史邮件主题做回退——relevant=1 会自我放大成全公司批次号池；没建项目就诚实地让项目维度为 0
  const chipHome = process.env.CHIP_HOME || 'D:/Chipagent-1.0.3';
  const projectsDir = chipHome + '/data/data/projects';
  try {
    const fs = require('fs');
    for (const dir of fs.readdirSync(projectsDir)) {
      if (String(dir).startsWith('.')) continue;
      (String(dir).toUpperCase().match(BATCH_RE) || []).forEach(c => projectCodes!.add(c));
      const yaml = projectsDir + '/' + dir + '/project.yaml';
      if (fs.existsSync(yaml)) {
        // ponytail: 只按行抓 name/chips 值，不引入 yaml 解析依赖
        for (const line of fs.readFileSync(yaml, 'utf8').split('\n')) {
          const m = /^\s*(name|chips|description)\s*:\s*(.+)$/.exec(line);
          if (m) (String(m[2]).toUpperCase().match(BATCH_RE) || []).forEach(c => projectCodes!.add(c));
        }
      }
    }
  } catch { }
  return projectCodes;
}

export type ScoreDecision = 'P0' | 'P1' | 'P2' | 'irrelevant' | 'llm';

export function scoreMail(
  mail: { subject?: string; senderEmail?: string; toRecipients?: string[]; ccRecipients?: string[]; body?: string },
  db: MailDB,
  config?: { userAlias?: string; userEmail?: string; p0Keywords?: string[]; p1Keywords?: string[]; excludeKeywords?: string[] },
): { score: number; parts: { sender: number; recipient: number; project: number; content: number; callout: number }; decision: ScoreDecision } {
  const cfg = config || {};
  const parts = { sender: 0, recipient: 0, project: 0, content: 0, callout: 0 };
  const subjectRaw = String(mail.subject || '');
  const subject = subjectRaw.toLowerCase();

  // 发件人：相关发件人只够把邮件抬到 P2；P1 需要关键词/项目/告警等内容理由（30 分曾致 P1 518 封）
  const sender = db.getSender(mail.senderEmail || '');
  if (sender && sender.relevant === 1) parts.sender += 17;
  else if (!sender) parts.sender += 5; // 陌生发件人：中性偏保守

  // 收件人
  const userEmail = String(cfg.userEmail || '').toLowerCase();
  const to = (mail.toRecipients || []).map(r => String(r).toLowerCase());
  const cc = (mail.ccRecipients || []).map(r => String(r).toLowerCase());
  if (userEmail && to.length === 1 && to[0].includes(userEmail)) parts.recipient += 20; // 单独发给我
  else if (userEmail && to.some(r => r.includes(userEmail))) parts.recipient += 12;
  else if (to.length > 0) parts.recipient += 12; // ponytail: 未配置 userEmail 时 To 一律 12 分兜底
  else if (cc.length > 0) parts.recipient += 3; // 纯抄送/群发

  // 项目：主题批次号命中"我的项目" → 最强业务信号（用户确认：关于我项目的邮件都重要）
  const codes = subjectRaw.toUpperCase().match(BATCH_RE) || [];
  if (codes.length > 0 && codes.some(c => getProjectCodes().has(c))) parts.project += 40;

  // 内容：关键词
  if ((cfg.p0Keywords || []).some(kw => subject.includes(String(kw).toLowerCase()))) parts.content += 30;
  if ((cfg.p1Keywords || []).some(kw => subject.includes(String(kw).toLowerCase()))) parts.content += 15;
  if (NOISE_WORDS.some(kw => subject.includes(kw))) parts.content -= 15;
  if ((cfg.excludeKeywords || []).some(kw => subject.includes(String(kw).toLowerCase()))) parts.content -= 40;
  // ponytail: 附件特征已删——has_attachments 是数量(0~36)，752/955 非零，弱信号只会搅浑边界带

  // 指名：正文点名用户（良率通知正文会写"罗工请分析"，点名谁邮件就是谁的——用户确认的业务规则）
  const body = String(mail.body || '');
  const identity = String(cfg.userAlias || cfg.userEmail || '').toLowerCase();
  if (body && identity) {
    const surname = aliasToSurname(identity);
    if ((surname && body.includes(surname + '工')) || body.toLowerCase().includes(identity)) parts.callout += 30;
  }
  const score = parts.sender + parts.recipient + parts.project + parts.content + parts.callout;
  if (sender && sender.relevant === 0 && score < 30) return { score, parts, decision: 'irrelevant' };
  // 业务规则（用户确认）：关于我项目的邮件至少 P1；但 P0 必须带强内容信号（良率告警等，停线不走邮件）
  if (score >= 65) return { score, parts, decision: (parts.content >= 30 || parts.callout >= 30) ? 'P0' : 'P1' };
  if (score >= 40) return { score, parts, decision: 'P1' };
  if (score >= 30) return { score, parts, decision: 'llm' }; // 真边界带（如陌生发件人+强关键词）
  if (score >= 12) return { score, parts, decision: 'P2' };
  return { score, parts, decision: 'irrelevant' };
}

/** 定级理由：带上分项明细，界面上能看到"为什么" */
export function scoreReason(s: { score: number; parts?: Record<string, number> }): string {
  const p = s.parts || {};
  return `打分${s.score}[发${p.sender || 0} 收${p.recipient || 0} 项目${p.project || 0} 内容${p.content || 0} 指名${p.callout || 0}]`;
}
