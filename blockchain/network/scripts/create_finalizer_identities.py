#!/usr/bin/env python3
"""Issue dedicated Fabric MSP identities with the election_finalizer attribute."""

import datetime
import json
from pathlib import Path
import shutil
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ObjectIdentifier

FABRIC_ATTR_OID = ObjectIdentifier("1.2.3.4.5.6.7.8.1")


def issue_finalizer_msp(org_dir: Path, user_name: str, role_value: str) -> Path:
    ca_cert_path = next((org_dir / "ca").glob("*-cert.pem"))
    ca_key_path = org_dir / "ca" / "priv_sk"
    tlsca_cert_path = next((org_dir / "tlsca").glob("*-cert.pem"))

    ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
    ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)

    user_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "California"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "San Francisco"),
        x509.NameAttribute(NameOID.COMMON_NAME, user_name),
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    attrs_payload = json.dumps({"attrs": {"role": role_value}}, separators=(",", ":")).encode("utf-8")

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(user_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.KeyUsage(
            digital_signature=True,
            content_commitment=False,
            key_encipherment=False,
            data_encipherment=False,
            key_agreement=False,
            key_cert_sign=False,
            crl_sign=False,
            encipher_only=False,
            decipher_only=False,
        ), critical=True)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.UnrecognizedExtension(FABRIC_ATTR_OID, attrs_payload), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    msp_dir = org_dir / "users" / user_name / "msp"
    for sub in ("cacerts", "tlscacerts", "keystore", "signcerts", "admincerts"):
        (msp_dir / sub).mkdir(parents=True, exist_ok=True)

    shutil.copy2(ca_cert_path, msp_dir / "cacerts" / ca_cert_path.name)
    shutil.copy2(tlsca_cert_path, msp_dir / "tlscacerts" / tlsca_cert_path.name)

    key_pem = user_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    (msp_dir / "keystore" / "priv_sk").write_bytes(key_pem)

    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    (msp_dir / "signcerts" / f"{user_name}-cert.pem").write_bytes(cert_pem)
    (msp_dir / "admincerts" / f"{user_name}-cert.pem").write_bytes(cert_pem)
    return msp_dir


def main():
    crypto_root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        "/Users/poorna-yashas/Documents/voting-blockchain/blockchain/network/crypto-config"
    )
    org1_msp = issue_finalizer_msp(
        crypto_root / "peerOrganizations" / "org1.ec.gov",
        "Finalizer@org1.ec.gov",
        "election_finalizer",
    )
    org2_msp = issue_finalizer_msp(
        crypto_root / "peerOrganizations" / "org2.observer.org",
        "Finalizer@org2.observer.org",
        "election_finalizer",
    )
    print(f"Created {org1_msp}")
    print(f"Created {org2_msp}")


if __name__ == "__main__":
    main()
