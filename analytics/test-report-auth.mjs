import test from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPair, SignJWT } from 'jose';
import { authorizeReport, audience } from './report-auth.mjs';
const { privateKey, publicKey } = await generateKeyPair('RS256');
const claims = {
 repository: 'ogasawara-app/ogacale-analytics', repository_id: '1495050069',
 repository_owner_id: '361774354', repository_visibility: 'private',
 ref: 'refs/heads/main', ref_type: 'branch', event_name: 'workflow_dispatch',
 workflow_ref: 'ogasawara-app/ogacale-analytics/.github/workflows/analytics-export.yml@refs/heads/main'
};
async function request(overrides = {}, key = privateKey) {
 const token = await new SignJWT({ ...claims, ...overrides }).setProtectedHeader({ alg: 'RS256' })
  .setIssuer('https://token.actions.githubusercontent.com').setAudience(audience)
  .setSubject('repo:ogasawara-app@361774354/ogacale-analytics@1495050069:ref:refs/heads/main')
  .setIssuedAt().setNotBefore('0s').setExpirationTime('5m').sign(key);
 return new Request(audience + '/report', { headers: { Authorization: 'Bearer ' + token } });
}
test('only the private main export workflow can read reports', async () => {
 assert.equal(await authorizeReport(await request(), publicKey), true);
 for (const patch of [{ repository_id: '1' }, { repository_owner_id: '1' }, { repository: 'attacker/repo' },
   { repository_visibility: 'public' }, { ref: 'refs/heads/other' }, { ref_type: 'tag' },
   { workflow_ref: 'different workflow' }, { event_name: 'pull_request' }]) {
   assert.equal(await authorizeReport(await request(patch), publicKey), false);
 }
 const other = await generateKeyPair('RS256');
 assert.equal(await authorizeReport(await request({}, other.privateKey), publicKey), false);
 for (const overrides of [{ aud: 'wrong' }, { iss: 'https://evil.test' }, { sub: 'wrong' },
   { exp: 1 }, { iat: 1 }, { nbf: Math.floor(Date.now()/1000)+3600 }]) {
   const token = await new SignJWT({ ...claims, aud: audience, iss: 'https://token.actions.githubusercontent.com',
     sub: 'repo:ogasawara-app@361774354/ogacale-analytics@1495050069:ref:refs/heads/main', iat: Math.floor(Date.now()/1000),
     nbf: Math.floor(Date.now()/1000), exp: Math.floor(Date.now()/1000)+300, ...overrides })
     .setProtectedHeader({ alg: 'RS256' }).sign(privateKey);
   assert.equal(await authorizeReport(new Request(audience, { headers: { Authorization: 'Bearer '+token } }), publicKey), false);
 }
});
