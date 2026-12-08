"""Create local credentials and add missing settings when upgrading."""
import os
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile

root = Path(__file__).resolve().parents[1]
env_file = root / '.env'
existing = env_file.read_text() if env_file.exists() else ''
template = (root / '.env.example').read_text().splitlines()
generated = {'POSTGRES_PASSWORD': 24, 'AWS_SECRET_ACCESS_KEY': 32, 'JWT_SECRET': 32}
lines = existing.splitlines() if existing else template.copy()
keys = set()
for i, line in enumerate(lines):
    key, sep, value = line.partition('=')
    if sep and not line.startswith('#'):
        keys.add(key)
        if key in generated and not value.strip():
            lines[i] = f'{key}={token_hex(generated[key])}'
for line in template:
    key, sep, _ = line.partition('=')
    if sep and not line.startswith('#') and key not in keys:
        lines.append(f'{key}={token_hex(generated[key])}' if key in generated else line)
updated = '\n'.join(lines) + '\n'
if updated != existing:
    with NamedTemporaryFile('w', dir=root, prefix='.env.', delete=False) as out:
        out.write(updated)
    os.replace(out.name, env_file)
print('Local settings ready')
