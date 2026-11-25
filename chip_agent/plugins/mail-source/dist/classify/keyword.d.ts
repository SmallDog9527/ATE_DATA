/**
 * keyword.ts — 本地关键词预筛 P0/P1/P2
 */
export declare function preClassify(subject: string, body: string, p0Keywords: string[], p1Keywords: string[]): 'P0' | 'P1' | 'P2' | null;
export declare function hitsExclude(subject: string, excludeKeywords: string[]): boolean;
