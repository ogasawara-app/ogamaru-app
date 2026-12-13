import { createRemoteJWKSet, jwtVerify } from 'jose';
const issuer = 'https://token.actions.githubusercontent.com';
const keys = createRemoteJWKSet(new URL(issuer + '/.well-known/jwks'));
export const audience = 'https://ogacale-analytics.ogasawara-app.workers.dev';
export async function authorizeReport(request, keySet = keys) {
  const header = request.headers.get('Authorization') || '';
  if (!header.startsWith('Bearer ') || header.length > 20000) return false;
  try {
    const { payload: p } = await jwtVerify(header.slice(7), keySet, {
      issuer, audience, algorithms: ['RS256'], maxTokenAge: '10m',
      requiredClaims: ['exp', 'iat', 'nbf', 'sub'], clockTolerance: 5
    });
    return p.repository === 'ogasawara-app/ogacale-analytics' && p.repository_id === '1495050069' &&
      p.repository_owner_id === '361774354' && p.repository_visibility === 'private' &&
      p.ref === 'refs/heads/main' && p.ref_type === 'branch' &&
      p.workflow_ref === 'ogasawara-app/ogacale-analytics/.github/workflows/analytics-export.yml@refs/heads/main' &&
      ['schedule', 'workflow_dispatch'].includes(p.event_name) &&
      p.sub === 'repo:ogasawara-app@361774354/ogacale-analytics@1495050069:ref:refs/heads/main';
  } catch { return false; }
}
