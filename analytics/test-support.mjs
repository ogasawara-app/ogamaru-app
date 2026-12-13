import { DatabaseSync } from 'node:sqlite';
import { readFileSync } from 'node:fs';

// Execute the production SQL against SQLite, including real uniqueness/trigger/rollback behavior.
export function testDatabase() {
  const sqlite = new DatabaseSync(':memory:');
  sqlite.exec(readFileSync(new URL('./migrations/0001.sql', import.meta.url), 'utf8'));
  return {
    sqlite,
    prepare(sql) { return { bind(...params) { return { sql, params }; }, sql, params: [] }; },
    async batch(statements) {
      sqlite.exec('BEGIN');
      try {
        const results = statements.map(({ sql, params }) => {
          const statement = sqlite.prepare(sql);
          if (/^\s*SELECT/i.test(sql)) return { results: statement.all(...params).map(row => ({ ...row })) };
          return { results: [], meta: statement.run(...params) };
        });
        sqlite.exec('COMMIT');
        return results;
      } catch (error) { sqlite.exec('ROLLBACK'); throw error; }
    }
  };
}
