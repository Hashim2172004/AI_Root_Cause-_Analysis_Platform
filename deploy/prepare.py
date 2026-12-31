"""Prepare private Compose inputs without touching an existing database or rotating keys."""

import os
import re
import secrets
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local" / "deployment"
KEYS = STATE / "secrets"


def write(name, value):
    target = KEYS / name
    if target.exists():
        if target.read_text().strip() != value:
            raise SystemExit(
                f"Inconsistent {name}. Restore the original secrets directory."
            )
        return
    with target.open("x", encoding="ascii", newline="\n") as output:
        output.write(value + "\n")
    # Compose bind mounts are read by several non-root UIDs. Parent is private.
    target.chmod(0o444)


def prepare_tls():
    """Issue an isolated trust bundle once. Never persist the signing key."""
    target = STATE / "tls"
    services = ("postgres", "redis", "qdrant", "api", "prometheus")
    now = datetime.now(UTC)
    if target.exists():
        for name in services:
            cert = x509.load_pem_x509_certificate((target / f"{name}.crt").read_bytes())
            if cert.not_valid_after_utc <= now + timedelta(days=14):
                raise SystemExit(
                    "Rotate the expiring internal certificate bundle. See SECURITY.md."
                )
            if not (target / f"{name}.key").is_file():
                raise SystemExit("Incomplete TLS bundle")
        if not (target / "ca.crt").is_file():
            raise SystemExit("Internal CA missing")
        return

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "RootScope internal CA")]
    )
    pem = serialization.Encoding.PEM

    def issue(name, key, ca=False):
        builder = (
            x509.CertificateBuilder()
            .issuer_name(issuer)
            .subject_name(
                issuer
                if ca
                else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
            )
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=not ca,
                    content_commitment=False,
                    key_encipherment=not ca,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=ca,
                    crl_sign=ca,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.BasicConstraints(ca=ca, path_length=0 if ca else None),
                critical=True,
            )
        )
        if not ca:
            builder = builder.add_extension(
                x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False
            )
            builder = builder.add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
            )
        return builder.sign(ca_key, hashes.SHA256()).public_bytes(pem)

    with TemporaryDirectory(dir=STATE) as tmp:
        bundle = Path(tmp) / "tls"
        bundle.mkdir(mode=0o700)
        (bundle / "ca.crt").write_bytes(issue("ca", ca_key, True))
        for name in services:
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            (bundle / f"{name}.crt").write_bytes(issue(name, key))
            (bundle / f"{name}.key").write_bytes(
                key.private_bytes(
                    pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
                )
            )
        for path in bundle.iterdir():
            path.chmod(0o444)
        bundle.rename(target)


def prepare():
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    KEYS.mkdir(exist_ok=True, mode=0o700)
    if os.name == "posix":
        STATE.chmod(0o700)
        KEYS.chmod(0o700)
    names = ["admin", "owner", "api", "redis", "qdrant"]
    if not any(KEYS.iterdir()):
        for name in names:
            write(name, secrets.token_hex(32))
    for name in names:
        if not (KEYS / name).is_file() or not re.fullmatch(
            r"[0-9a-f]{64}", (KEYS / name).read_text().strip()
        ):
            raise SystemExit(
                "Incomplete key set. Restore the original secrets directory."
            )
    redis = (KEYS / "redis").read_text().strip()
    qdrant = (KEYS / "qdrant").read_text().strip()
    write(
        "redis.conf",
        f'requirepass "{redis}"\nsave ""\nappendonly no\nmaxmemory 96mb\nmaxmemory-policy noeviction',
    )
    write(
        "production.yaml", f'service:\n  api_key: "{qdrant}"\ntelemetry_disabled: true'
    )
    prepare_tls()
    for name, source, model in [
        (
            "embed",
            os.environ["RCA_MINILM_PATH"]
            if os.getenv("RCA_MINILM_PATH")
            else Path.home()
            / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
            "model.onnx",
        ),
        (
            "rerank",
            os.getenv("RCA_RERANKER_PATH", ROOT / ".local/reranker"),
            "model_quint8_avx2.onnx",
        ),
    ]:
        for rel in ("tokenizer.json", "onnx/" + model):
            target = STATE / "models" / name / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".part")
            shutil.copyfile(Path(source) / rel, tmp)
            tmp.chmod(0o444)
            tmp.replace(target)
    print("Compose secrets and models ready in .local/deployment")


if __name__ == "__main__":
    prepare()
