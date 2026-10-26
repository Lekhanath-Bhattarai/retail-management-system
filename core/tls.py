"""
The shop's own https certificate for phones on the Wi-Fi (D22). Phones only
allow the live camera scanner on https pages.

- A shop certificate authority (CA) is made once. Each phone installs its
  certificate (ca.crt) once; after that the phone trusts this PC's https address.
  The CA may only vouch for local names (*.local, the PC's name) and private
  addresses, so even if its key were stolen it could not impersonate real websites.
- The server certificate is made from the CA at every start when it is missing,
  about to expire, or the PC's names or addresses changed (a new router address).
  Phones keep trusting it, because they trust the CA.
"""

import datetime as dt
import ipaddress
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_YEARS = 20
SERVER_DAYS = 397  # the longest any browser accepts
RENEW_DAYS = 30
PRIVATE_NETWORKS = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"]


@dataclass(frozen=True)
class TlsFiles:
    ca_cert: Path
    ca_key: Path
    cert: Path
    key: Path

    @classmethod
    def in_dir(cls, folder: Path) -> "TlsFiles":
        folder = Path(folder)
        return cls(folder / "ca.crt", folder / "ca.key", folder / "server.crt", folder / "server.key")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))


def _load_key(path: Path):
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _make_ca(files: TlsFiles, shop: str, dns_names: list[str]) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = _name(f"{shop} shop system")
    now = _now()
    permitted = [x509.DNSName("local")] + [x509.DNSName(n) for n in dns_names if not n.endswith(".local")]
    permitted += [x509.IPAddress(ipaddress.ip_network(net)) for net in PRIVATE_NETWORKS]
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=365 * CA_YEARS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
            key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_key(files.ca_key, key)
    files.ca_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _wanted_names(cert: x509.Certificate) -> tuple[set, set]:
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return set(san.get_values_for_type(x509.DNSName)), {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}


def _server_cert_ok(files: TlsFiles, ca: x509.Certificate, dns_names: set, ips: set) -> bool:
    if not (files.cert.exists() and files.key.exists()):
        return False
    try:
        cert = x509.load_pem_x509_certificate(files.cert.read_bytes())
        names = _wanted_names(cert)
    except (ValueError, x509.ExtensionNotFound):
        return False
    return (
        cert.issuer == ca.subject
        and cert.not_valid_after_utc - _now() > dt.timedelta(days=RENEW_DAYS)
        and names == (dns_names, ips)
    )


def ensure_certificates(folder: Path, *, shop: str, dns_names: list[str], ips: list[str]) -> TlsFiles:
    """Make the CA if missing and a server certificate for exactly these names."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = TlsFiles.in_dir(folder)
    if not (files.ca_cert.exists() and files.ca_key.exists()):
        _make_ca(files, shop, dns_names)
    ca = x509.load_pem_x509_certificate(files.ca_cert.read_bytes())
    wanted_dns, wanted_ips = set(dns_names), set(ips)
    if _server_cert_ok(files, ca, wanted_dns, wanted_ips):
        return files

    ca_key = _load_key(files.ca_key)
    key = ec.generate_private_key(ec.SECP256R1())
    now = _now()
    alt_names = [x509.DNSName(n) for n in sorted(wanted_dns)]
    alt_names += [x509.IPAddress(ipaddress.ip_address(ip)) for ip in sorted(wanted_ips)]
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(sorted(wanted_dns)[0] if wanted_dns else "localhost"))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=SERVER_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
            key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(alt_names), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_key(files.key, key)
    files.cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return files
