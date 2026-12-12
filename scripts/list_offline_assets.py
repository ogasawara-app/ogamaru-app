"""Refresh the service worker's explicit, versioned local asset list."""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parent.parent
assets = sorted('./' + p.relative_to(ROOT).as_posix()
                for p in (ROOT / 'assets').rglob('*')
                if p.suffix in {'.js', '.css', '.woff2'})
path = ROOT / 'sw.js'
text = path.read_text()
block = '// BEGIN LOCAL ASSETS (scripts/list_offline_assets.py)\nconst LOCAL_ASSETS = ' + json.dumps(assets, indent=2) + ';\n// END LOCAL ASSETS'
if '// BEGIN LOCAL ASSETS' in text:
    text = re.sub(r'// BEGIN LOCAL ASSETS.*?// END LOCAL ASSETS', lambda _: block, text, flags=re.S)
else:
    text = text.replace("const EXTERNAL =", block + '\nconst EXTERNAL =', 1)
path.write_text(text)
print(f'{len(assets)} local assets')
