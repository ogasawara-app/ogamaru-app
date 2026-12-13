// Runs inside Cloudflare Builds with its existing scoped build credential.
// Generate the hashing secret once; never print it or rotate it during deploys.
import { spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
const config = fileURLToPath(new URL('wrangler.jsonc', import.meta.url));
function run(args, input) {
  const result = spawnSync('npx', ['--yes', 'wrangler@4.173.1', ...args, '--config', config], {
    encoding: 'utf8', input, stdio: ['pipe', 'pipe', 'pipe'], maxBuffer: 4 * 1024 * 1024
  });
  if (result.status !== 0) throw new Error('Cloudflare command failed: ' + args.slice(0, 2).join(' '));
  return result.stdout;
}
try {
  const secrets = JSON.parse(run(['secret', 'list']));
  if (!Array.isArray(secrets)) throw new Error('Invalid secret inventory');
  if (!secrets.some(x => x.name === 'HASH_SECRET')) {
    run(['secret', 'put', 'HASH_SECRET'], randomBytes(32).toString('hex'));
    console.log('Hashing secret initialized.');
  }
  run(['deploy']);
  console.log('Analytics worker deployed.');
} catch (error) { console.error(error.message); process.exitCode = 1; }
