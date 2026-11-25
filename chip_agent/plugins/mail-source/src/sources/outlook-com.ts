/**
 * outlook-com.ts — Outlook COM 源，通过 PowerShell 桥接读取邮件
 */
import { spawn, ChildProcess } from 'child_process';
import { join } from 'path';
import { EventEmitter } from 'events';

export interface RawMail {
  entryId: string;
  subject: string;
  senderName: string;
  senderEmail: string;
  receivedTime: number;
  body?: string;
  unread?: boolean;
  hasAttachments: number;
  attachmentNames: string[];
  attachmentSizes?: number[];
  conversationId?: string;
  conversationIndex?: string;
  toRecipients: string[];
  ccRecipients: string[];
}

const PS_SCRIPT = join(__dirname, '..', '..', 'scripts', 'outlook-bridge.ps1');

function runPowerShell(args: string[]): Promise<{ stdout: string; stderr: string }> {
  if (process.platform !== 'win32') {
    return Promise.resolve({ stdout: '{"total":0}', stderr: '' });
  }
  return new Promise((resolve, reject) => {
    const ps = spawn('powershell.exe', [
      '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
      '-File', PS_SCRIPT, ...args
    ], { windowsHide: true });
    let stdout = '', stderr = '';
    ps.on('error', err => reject(err));
    ps.stdout.on('data', d => stdout += d);
    ps.stderr.on('data', d => stderr += d);
    ps.on('close', code => {
      if (code === 0) resolve({ stdout, stderr });
      else reject(new Error(`PowerShell exited ${code}: ${stderr}`));
    });
  });
}

export class OutlookCOMSource extends EventEmitter {
  private watchProcess: ChildProcess | null = null;

  async count(since: Date): Promise<number> {
    const { stdout } = await runPowerShell(['-Mode', 'count', '-SinceDate', since.toISOString()]);
    const parsed = JSON.parse(stdout.trim());
    if (parsed.error) throw new Error(parsed.error);
    return parsed.total || 0;
  }

  async *fetch(since: Date, onProgress?: (done: number, total: number) => void): AsyncIterable<RawMail> {
    const total = await this.count(since);
    let done = 0;
    const batchSize = 50;

    for (let offset = 0; offset < total; offset += batchSize) {
      const { stdout } = await runPowerShell([
        '-Mode', 'fetch',
        '-SinceDate', since.toISOString(),
        '-BatchSize', String(batchSize),
        '-Offset', String(offset)
      ]);

      const lines = stdout.trim().split('\n').filter(l => l.trim());
      for (const line of lines) {
        try {
          const obj = JSON.parse(line);
          if (obj.error) { console.error('PS error:', obj.error); continue; }
          done++;
          if (onProgress) onProgress(done, total);
          yield {
            entryId: obj.entryId,
            subject: obj.subject || '',
            senderName: obj.senderName || '',
            senderEmail: obj.senderEmail || '',
            receivedTime: obj.receivedTime || 0,
            body: obj.body,
            unread: !!obj.unread,
            hasAttachments: obj.hasAttachments || 0,
            attachmentNames: obj.attachmentNames || [],
            attachmentSizes: obj.attachmentSizes || [],
            conversationId: obj.conversationId,
            conversationIndex: obj.conversationIndex,
            toRecipients: obj.toRecipients || [],
            ccRecipients: obj.ccRecipients || [],
          };
        } catch { /* skip unparseable */ }
      }
    }
  }

  startWatch(onNewMail: (mail: RawMail) => void): void {
    if (process.platform !== 'win32') {
      return;
    }
    this.watchProcess = spawn('powershell.exe', [
      '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
      '-File', PS_SCRIPT, '-Mode', 'watch'
    ], { windowsHide: true });

    let buffer = '';
    this.watchProcess.stdout?.on('data', (data: Buffer) => {
      buffer += data.toString();
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const obj = JSON.parse(line);
          if (obj.event === 'newmail' && !obj.error) {
            onNewMail({
              entryId: obj.entryId,
              subject: obj.subject || '',
              senderName: obj.senderName || '',
              senderEmail: obj.senderEmail || '',
              receivedTime: obj.receivedTime || 0,
              body: obj.body,
              unread: !!obj.unread,
              hasAttachments: obj.hasAttachments || 0,
              attachmentNames: obj.attachmentNames || [],
              conversationId: obj.conversationId,
              toRecipients: obj.toRecipients || [],
              ccRecipients: obj.ccRecipients || [],
            });
          }
        } catch { /* skip */ }
      }
    });

    this.watchProcess.on('error', (err) => {
      console.error('Outlook watch error:', err.message);
      this.emit('error', err);
    });
  }

  stopWatch(): void {
    if (this.watchProcess) {
      this.watchProcess.kill();
      this.watchProcess = null;
    }
  }

  async getDetail(entryId: string): Promise<RawMail> {
    const { stdout } = await runPowerShell(['-Mode', 'detail', '-EntryId', entryId]);
    const obj = JSON.parse(stdout.trim());
    if (obj.error) throw new Error(obj.error);
    return {
      entryId: obj.entryId,
      subject: obj.subject || '',
      senderName: obj.senderName || '',
      senderEmail: obj.senderEmail || '',
      receivedTime: obj.receivedTime || 0,
      body: obj.body || '',
      unread: !!obj.unread,
      hasAttachments: obj.hasAttachments || 0,
      attachmentNames: obj.attachmentNames || [],
      toRecipients: [],
      ccRecipients: [],
    };
  }

  /** 批量刷新未读状态：返回窗口内 {entryId, unread} 列表（桥 -Mode unreadsync） */
  async unreadSync(since?: Date): Promise<{ entryId: string; unread: boolean }[]> {
    const args = ['-Mode', 'unreadsync'];
    if (since) args.push('-SinceDate', since.toISOString());
    const { stdout } = await runPowerShell(args);
    const out: { entryId: string; unread: boolean }[] = [];
    for (const line of stdout.trim().split('\n')) {
      if (!line.trim()) continue;
      try {
        const obj = JSON.parse(line);
        if (obj.entryId && !obj.error) out.push({ entryId: obj.entryId, unread: !!obj.unread });
      } catch { /* skip */ }
    }
    return out;
  }

  /** 标记已读：PA 直写 UnRead=false（免弹窗路径，不碰地址簿） */
  async markRead(entryId: string): Promise<boolean> {
    const { stdout } = await runPowerShell(['-Mode', 'markread', '-EntryId', entryId]);
    try {
      const obj = JSON.parse(stdout.trim());
      return !obj.error;
    } catch { return false; }
  }

  async sendReply(entryId: string, body: string): Promise<void> {
    const { stdout } = await runPowerShell(['-Mode', 'send', '-EntryId', entryId, body]);
    const obj = JSON.parse(stdout.trim());
    if (obj.error) throw new Error(obj.error);
  }
}
