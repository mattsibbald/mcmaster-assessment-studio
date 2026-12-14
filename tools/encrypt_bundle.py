"""Encrypt data/ and knowledge/ into assets/data_bundle.enc.

    DATA_KEY=<key> python tools/encrypt_bundle.py
    python tools/encrypt_bundle.py --new-key     # generate a key, print it once, and encrypt
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.bundle import BUNDLE, make_bundle  # noqa: E402

if "--new-key" in sys.argv:
    from cryptography.fernet import Fernet
    key = Fernet.generate_key().decode()
    print(f'DATA_KEY = "{key}"')
else:
    key = os.environ["DATA_KEY"]
BUNDLE.parent.mkdir(exist_ok=True)
BUNDLE.write_bytes(make_bundle(key))
print(f"Wrote {BUNDLE} ({BUNDLE.stat().st_size:,} bytes)")
