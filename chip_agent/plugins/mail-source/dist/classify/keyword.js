"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.preClassify = preClassify;
exports.hitsExclude = hitsExclude;
/**
 * keyword.ts — 本地关键词预筛 P0/P1/P2
 */
function preClassify(subject, body, p0Keywords, p1Keywords) {
    const text = (subject + ' ' + (body || '')).toLowerCase();
    for (const kw of p0Keywords) {
        if (text.includes(kw.toLowerCase()))
            return 'P0';
    }
    for (const kw of p1Keywords) {
        if (text.includes(kw.toLowerCase()))
            return 'P1';
    }
    return null;
}
function hitsExclude(subject, excludeKeywords) {
    const text = (subject || '').toLowerCase();
    return excludeKeywords.some(kw => text.includes(kw.toLowerCase()));
}
