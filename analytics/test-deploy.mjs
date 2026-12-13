import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, delimiter } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
test('deploy preserves an existing key and fails closed when inventory fails', () => {
 const dir = mkdtempSync(join(tmpdir(), 'analytics-deploy-'));
 try {
  const log = join(dir, 'calls');
  writeFileSync(join(dir, 'npx'), `#!/usr/bin/env node
const fs=require('fs');const args=process.argv.slice(2);
fs.appendFileSync(process.env.TEST_CALLS, args.slice(2,4).join(' ')+'\\n');
if(args[2]==='secret' && args[3]==='list') {
 if(process.env.TEST_MODE==='fail')process.exit(1);
 console.log(process.env.TEST_MODE==='exists'?'[{"name":"HASH_SECRET"}]':'[]');
} else if(args[2]==='secret' && args[3]==='put') {
 const value=fs.readFileSync(0,'utf8');
 if(!/^[0-9a-f]{64}$/.test(value))process.exit(2);
}
`, { mode: 0o755 });
  for(const mode of ['exists','missing','fail']) {
   writeFileSync(log,'');
   const result=spawnSync(process.execPath,[fileURLToPath(new URL('deploy.mjs',import.meta.url))], {
    encoding:'utf8',env:{...process.env,PATH:dir+delimiter+process.env.PATH,TEST_CALLS:log,TEST_MODE:mode}
   });
   const calls=readFileSync(log,'utf8');
   assert.equal(result.status,mode==='fail'?1:0);
   assert.equal(calls.includes('secret put'),mode==='missing');
   assert.equal(calls.includes('deploy '),mode!=='fail');
   assert.ok(!/[0-9a-f]{64}/.test(result.stdout+result.stderr));
  }
 } finally { rmSync(dir,{recursive:true,force:true}); }
});
