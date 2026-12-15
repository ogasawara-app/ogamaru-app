"""Copy allowlisted aggregate metrics to a verified private GitHub repository.

Credentials belong in Actions secrets, never in files, query strings, or logs.
"""
import base64
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import Request
from urllib.error import HTTPError
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

COUNTS = ('opens', 'browsers', 'new_browsers')
LEGACY_COUNTS = (*COUNTS, 'returning_browsers')
PWA_COUNTS = ('installs', 'standalone_browsers')


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timestamp must have a timezone')
    return parsed


def validate(report, now=None):
    now = now or datetime.now(timezone.utc)
    fields = {'schema', 'timezone', 'generated_at', 'measurement_started_at',
              'population', 'metric', 'periods', 'rolling'}
    if not isinstance(report, dict) or type(report.get('schema')) is not int or report['schema'] not in (1, 2, 3):
        raise ValueError('unexpected report schema')
    counts = COUNTS if report['schema'] == 3 else LEGACY_COUNTS
    pwa_fields = set(PWA_COUNTS) if report['schema'] == 2 else set()
    if report['schema'] == 2:
        fields.add('pwa_measurement_started_at')
    if set(report) != fields:
        raise ValueError('unexpected report schema')
    if report['timezone'] != 'Asia/Tokyo' or report['metric'] != 'browser_ids_not_people':
        raise ValueError('unexpected metric')
    if report['population'] != 'JP browsers with cookies available; excludes opt-out, GPC, DNT and offline-only use':
        raise ValueError('unexpected population')
    if abs((now - timestamp(report['generated_at'])).total_seconds()) > 600:
        raise ValueError('report is stale')
    if timestamp(report['measurement_started_at']) > now:
        raise ValueError('measurement has not started')
    pwa_day = None
    if report.get('pwa_measurement_started_at') is not None:
        pwa_start = timestamp(report['pwa_measurement_started_at'])
        if not timestamp(report['measurement_started_at']) <= pwa_start <= timestamp(report['generated_at']):
            raise ValueError('invalid PWA measurement start')
        pwa_day = pwa_start.astimezone(timezone(timedelta(hours=9))).date().isoformat()
    if not isinstance(report['periods'], list) or not isinstance(report['rolling'], list):
        raise ValueError('invalid period list')
    seen = set()
    for row in report['periods']:
        if set(row) != {'period', 'start_day', 'end_day', 'last_event_at', *counts, *pwa_fields}:
            raise ValueError('unexpected period fields')
        if not re.fullmatch(r'(day|week):\d{4}-\d{2}-\d{2}|month:\d{4}-\d{2}', row['period']):
            raise ValueError('unexpected period')
        if row['period'] in seen:
            raise ValueError('duplicate period')
        seen.add(row['period'])
        timestamp(row['last_event_at'])
        validate_counts(row, counts)
        validate_pwa_counts(row, pwa_fields, pwa_day)
    if sorted(row['days'] for row in report['rolling']) != [7, 30]:
        raise ValueError('unexpected rolling periods')
    for row in report['rolling']:
        if set(row) != {'days', 'start_day', 'end_day', *counts, *pwa_fields}:
            raise ValueError('unexpected rolling fields')
        validate_counts(row, counts)
        validate_pwa_counts(row, pwa_fields, pwa_day)
    # Accept older deployments during rollout, but persist only the three metrics.
    result = {key: value for key, value in report.items() if key != 'pwa_measurement_started_at'}
    result['schema'] = 3
    for group in ('periods', 'rolling'):
        result[group] = [{key: value for key, value in row.items()
                          if key not in (*PWA_COUNTS, 'returning_browsers')}
                         for row in report[group]
                         if not (report['schema'] == 2 and group == 'periods' and row['opens'] == 0)]
    return result


def validate_pwa_counts(row, fields, start_day):
    measured = start_day is not None and row['end_day'] >= start_day
    for key in fields:
        if measured:
            if type(row[key]) is not int or row[key] < 0:
                raise ValueError('invalid PWA count')
        elif row[key] is not None:
            raise ValueError('PWA period before measurement must be null')


def validate_counts(row, counts=COUNTS):
    for key in ('start_day', 'end_day'):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', row[key]):
            raise ValueError('invalid day')
        datetime.strptime(row[key], '%Y-%m-%d')
    if row['start_day'] > row['end_day']:
        raise ValueError('reversed period')
    if any(type(row[key]) is not int or row[key] < 0 for key in counts):
        raise ValueError('invalid count')
    if row['opens'] < row['browsers'] or row['browsers'] < row['new_browsers']:
        raise ValueError('inconsistent counts')
    if 'returning_browsers' in counts and row['browsers'] != row['new_browsers'] + row['returning_browsers']:
        raise ValueError('inconsistent counts')


def request_json(url, token, method='GET', body=None):
    request = Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                      headers={'Authorization': 'Bearer ' + token, 'User-Agent': 'ogacale-aggregate-export',
                               'Accept': 'application/json', 'Content-Type': 'application/json'})
    # Do not follow redirects with credentials to another host.
    from urllib.request import build_opener, HTTPRedirectHandler

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    with build_opener(NoRedirect).open(request, timeout=30) as response:
        raw = response.read(8_000_001)
        if len(raw) > 8_000_000:
            raise ValueError('response too large')
        return json.loads(raw)


def export(endpoint, report_token, repository, github_token):
    parsed = urlparse(endpoint)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
        raise ValueError('invalid collector origin')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('invalid report repository')
    if not report_token or not github_token:
        raise ValueError('missing secret')
    repo_url = 'https://api.github.com/repos/' + repository
    print('Checking private destination.')
    metadata = request_json(repo_url, github_token)
    if metadata.get('private') is not True:
        raise ValueError('report destination must be private')
    print('Reading authenticated aggregate report.')
    report = validate(request_json(endpoint.rstrip('/') + '/report', report_token))
    target = repo_url + '/contents/ogacale-analytics/latest.json'
    content = base64.b64encode((json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()).decode()
    payload = {'message': 'Update aggregate browser counts', 'content': content}
    try:
        previous = request_json(target, github_token)
        payload['sha'] = previous['sha']
    except HTTPError as error:
        if error.code != 404:
            raise
    print('Saving aggregate report.')
    request_json(target, github_token, 'PUT', payload)


def oidc_token(endpoint):
    # GitHub provides a short-lived request credential only to this Actions job.
    url = urlparse(os.environ.get('ACTIONS_ID_TOKEN_REQUEST_URL', ''))
    if url.scheme != 'https' or not url.hostname or not url.hostname.endswith('.actions.githubusercontent.com') or url.username or url.password:
        raise ValueError('invalid OIDC issuer request URL')
    query = [(k, v) for k, v in parse_qsl(url.query) if k != 'audience']
    query.append(('audience', endpoint.rstrip('/')))
    result = request_json(urlunparse(url._replace(query=urlencode(query))), os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN'])
    if not isinstance(result.get('value'), str) or not result['value']:
        raise ValueError('missing OIDC token')
    return result['value']


def main():
    try:
        print('Requesting short-lived workflow identity.')
        endpoint = os.environ['ANALYTICS_ENDPOINT']
        export(endpoint, oidc_token(endpoint), os.environ['ANALYTICS_REPORT_REPOSITORY'], os.environ['ANALYTICS_GITHUB_TOKEN'])
    except Exception as error:
        print('Failure category: ' + type(error).__name__ + ((' HTTP ' + str(error.code)) if isinstance(error, HTTPError) else ''), file=sys.stderr)
        # HTTP exceptions may contain sensitive destinations/body; never dump them.
        print('Analytics export failed; the previously saved report was not replaced unless the final write completed.', file=sys.stderr)
        return 1
    print('Aggregate report saved to the private repository.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
