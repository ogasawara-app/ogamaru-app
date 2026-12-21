"""Deliver a confirmed snapshot. The short-lived identity is bound to these exact bytes."""
import hashlib
import json
import os
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def send():
    client = build_opener(Direct())
    data = json.loads(Path('schedule_data.json').read_bytes())
    view = data["confirmed_view"]
    data["confirmed_view"] = {k:view[k] for k in ("confirmation_schema","pending_ships",
        "oga_confirmed_iso","haha_confirmed_iso","notice_schema","alerts","persisted_overrides",
        "cancellations","source_status","hahajima_live_rows")}
    body = json.dumps({k:data[k] for k in (
        'schema_version','notice_schema','source_status','oga_checked_iso',
        'haha_checked_iso','confirmed_view')}, separators=(',',':'),ensure_ascii=False).encode()
    url = os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']
    url += ('&' if '?' in url else '?')+'audience=urn:shimakoho:notice:'+hashlib.sha256(body).hexdigest()
    auth = 'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']
    with client.open(Request(url,headers={'Authorization':auth}),timeout=6) as result:
        token = json.load(result)['value']
    with client.open(Request('https://shimakoho.peachychord8.chatgpt.site/api/live',
            data=body,headers={'Content-Type':'application/json','X-Notice-Token':token}),timeout=8) as r:
        return r.status==200 and r.read(32)==b'updated'

if __name__=='__main__':
    try:
        sent=send()
    except Exception:
        sent=False
    raise SystemExit(0 if sent else 1)
