"""Generate an offline Ed25519 artwork-review keypair on the review workstation."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path


def generate_keypair(private_key_path, public_key_path):
    private_path = Path(private_key_path)
    public_path = Path(public_key_path)
    if private_path.resolve() == public_path.resolve():
        raise ValueError("private_and_public_key_paths_must_differ")
    if private_path.exists() or public_path.exists():
        raise FileExistsError("refusing_to_overwrite_existing_reviewer_key")
    private_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as exc:
        raise RuntimeError("install cryptography before generating reviewer keys") from exc

    private = Ed25519PrivateKey.generate()
    private_pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())
    public_b64 = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
    created = []
    try:
        descriptor = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created.append(private_path)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(private_pem)
        descriptor = os.open(public_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        created.append(public_path)
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            stream.write(public_b64 + "\n")
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return {
        "private_key_path": str(private_path),
        "private_key_mode": "0600",
        "public_key_path": str(public_path),
        "public_key_base64": public_b64,
        "public_key_sha256": hashlib.sha256(
            base64.b64decode(public_b64)).hexdigest(),
        "private_key_printed": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--public-key", required=True)
    args = parser.parse_args(argv)
    result = generate_keypair(args.private_key, args.public_key)
    print("ASTRA_ART_REVIEW_KEYPAIR_CREATED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
