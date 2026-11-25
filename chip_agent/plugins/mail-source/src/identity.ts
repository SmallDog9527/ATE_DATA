import { execSync } from 'child_process';

/**
 * identity.ts — 自动识别本机用户身份（别名 = 邮箱前缀）
 *
 * 域/AzureAD 机器 `whoami /upn` 给出 chunhui.luo@halomicro.com，
 * 取 @ 前缀即公司账号。注意不能用 USERNAME 环境变量——
 * 它在本机是 "罗春辉ChuhuiLuo"（账户名），不是邮箱前缀。
 */
let cached: string | null = null;

export function detectUserAlias(): string {
  if (cached !== null) return cached;
  let a = '';
  try {
    const upn: string = execSync('whoami /upn', { timeout: 5000, windowsHide: true }).toString().trim();
    if (upn.includes('@')) a = upn.split('@')[0].trim().toLowerCase();
  } catch { /* 非域机器 / whoami 不可用 → 空串，交由上层兜底 */ }
  cached = a;
  return a;
}
