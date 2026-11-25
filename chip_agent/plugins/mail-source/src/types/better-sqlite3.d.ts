/**
 * better-sqlite3 最小类型声明（any 化）。
 * 插件只把它当 KV/查询用，完整官方类型需要 node-gyp 环境才装得上，不值得。
 * 覆盖 mail-db.ts 的用法：import Database from 'better-sqlite3'；new Database(path)；
 * Database.Database 类型；prepare/exec/pragma/transaction。
 */
declare module 'better-sqlite3' {
  interface Statement {
    get(...params: any[]): any;
    all(...params: any[]): any[];
    run(...params: any[]): any;
  }
  interface DatabaseInstance {
    prepare(sql: string): Statement;
    exec(sql: string): void;
    pragma(sql: string): any;
    close(): void;
    transaction(fn: (...args: any[]) => void): (...args: any[]) => void;
  }
  interface DatabaseConstructor {
    new (path: string, options?: any): DatabaseInstance;
    (path: string, options?: any): DatabaseInstance;
  }
  const Database: DatabaseConstructor;
  namespace Database {
    export type Database = DatabaseInstance;
    export type Statement = Statement;
    export type RunResult = any;
  }
  export = Database;
}
