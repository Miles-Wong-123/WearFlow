"""Create local credentials without printing them or replacing an existing file."""
import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
env_file = root / ".env"
if env_file.exists():
    print("Keeping existing .env")
else:
    fields = (root / ".env.example").read_text().splitlines()
    generated = {"POSTGRES_PASSWORD": token_hex(24), "AWS_SECRET_ACCESS_KEY": token_hex(32)}
    with open(os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        for field in fields:
            key, _, value = field.partition("=")
            print(f"{key}={generated[key]}" if key in generated else field, file=out)
    print("Created local .env")
