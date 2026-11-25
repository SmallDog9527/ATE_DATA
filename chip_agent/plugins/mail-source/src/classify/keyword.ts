/**
 * keyword.ts — 本地关键词预筛 P0/P1/P2
 */
export function preClassify(
  subject: string,
  body: string,
  p0Keywords: string[],
  p1Keywords: string[]
): 'P0' | 'P1' | 'P2' | null {
  const text = (subject + ' ' + (body || '')).toLowerCase();
  
  for (const kw of p0Keywords) {
    if (text.includes(kw.toLowerCase())) return 'P0';
  }
  for (const kw of p1Keywords) {
    if (text.includes(kw.toLowerCase())) return 'P1';
  }
  return null;
}

export function hitsExclude(subject: string, excludeKeywords: string[]): boolean {
  const text = (subject || '').toLowerCase();
  return excludeKeywords.some(kw => text.includes(kw.toLowerCase()));
}
