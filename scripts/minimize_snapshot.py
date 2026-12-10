"""Migrate the saved snapshot without fetching sources or changing check times."""
import json
import sys
from pathlib import Path
from datetime import datetime
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ogamaru_updater import JST, public_snapshot, compute_fingerprint


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else 'schedule_data.json')
    data = public_snapshot(json.loads(path.read_text(encoding='utf-8')), datetime.now(JST))
    data['fingerprint'] = compute_fingerprint(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
