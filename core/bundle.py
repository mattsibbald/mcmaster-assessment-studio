"""Private curriculum data, shipped as an encrypted bundle.

The public repo holds only `assets/data_bundle.enc`. It contains the UGME objectives,
MCC objectives and the File 01-06 text, encrypted with Fernet (AES-128 + HMAC). The key
lives in Streamlit secrets as DATA_KEY. For local development, if plain `data/` and
`knowledge/` folders exist next to the code (they are git-ignored), those are used instead.

Rebuild the bundle after changing source documents:
    python tools/build_data.py            # writes data/ and knowledge/spec_*.md
    python tools/encrypt_bundle.py        # writes assets/data_bundle.enc (needs DATA_KEY)
"""
from __future__ import annotations

import io
import os
import tarfile
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "assets" / "data_bundle.enc"


def _key() -> str | None:
    key = os.environ.get("DATA_KEY")
    if key:
        return key
    try:
        import streamlit as st
        return st.secrets.get("DATA_KEY")
    except Exception:  # noqa: BLE001
        return None


@lru_cache
def data_root() -> Path:
    """Folder containing data/ and knowledge/."""
    if (ROOT / "data" / "ugme_objectives.json").exists() and (ROOT / "knowledge" / "spec_CAE.md").exists():
        return ROOT
    key = _key()
    if not key:
        raise RuntimeError("Curriculum data is encrypted and DATA_KEY is not set in Streamlit secrets.")
    if not BUNDLE.exists():
        raise RuntimeError(f"Encrypted data bundle not found at {BUNDLE}.")
    from cryptography.fernet import Fernet, InvalidToken
    try:
        raw = Fernet(key.encode()).decrypt(BUNDLE.read_bytes())
    except (InvalidToken, ValueError) as e:
        raise RuntimeError("DATA_KEY does not decrypt the data bundle.") from e
    out = Path(tempfile.mkdtemp(prefix="ugme_data_"))
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        tar.extractall(out, filter="data")
    return out


def make_bundle(key: str) -> bytes:
    from cryptography.fernet import Fernet
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(ROOT / "data", arcname="data")
        tar.add(ROOT / "knowledge", arcname="knowledge")
    return Fernet(key.encode()).encrypt(buf.getvalue())
