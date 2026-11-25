export interface Lesson {
    wrong: string;
    correct: string;
    ts: string;
}
export interface OpStat {
    count: number;
    last_ts: string;
}
export interface EvolutionData {
    lessons: Lesson[];
    operation_stats: Record<string, OpStat>;
    /** opKey → 最近一次出现的典型用户消息（技能生成时引用） */
    op_scenes: Record<string, string>;
    generated_skills: Record<string, string>;
    last_scan: string | null;
    total_scans: number;
}
export interface CollectorFileState {
    last_seq: number;
}
export interface CollectorState {
    files: Record<string, CollectorFileState>;
}
export interface SkillState {
    skills: Record<string, {
        state: string;
        use_count: number;
        first_used: string | null;
        last_used: string | null;
        created_at?: string;
    }>;
    last_curate_at: string | null;
}
export interface ScanResult {
    files_scanned: number;
    events_new: number;
    turns_settled: number;
    lessons_new: number;
    ops_updated: number;
    skill_uses: number;
    skills_created: string[];
    duration_ms: number;
    error?: string;
}
export interface CollectorConfig {
    chipHome: string;
    dshHome: string;
    sessionRoot: string;
    dataDir: string;
    skillsDir: string;
    autoSkillThreshold: number;
    logger?: any;
}
export declare class Collector {
    private cfg;
    private scanning;
    constructor(cfg: CollectorConfig);
    private readJson;
    private atomicWriteJson;
    loadEvolution(): EvolutionData;
    saveEvolution(d: EvolutionData): void;
    loadState(): CollectorState;
    saveState(s: CollectorState): void;
    loadSkillState(): SkillState;
    saveSkillState(s: SkillState): void;
    /** 记录一次自动技能使用（dsh 加载"自动-"技能时） */
    touchSkill(name: string, skillState: SkillState): void;
    scanOnce(): Promise<ScanResult>;
    private listSessionFiles;
    private scanFile;
    private createAutoSkill;
}
