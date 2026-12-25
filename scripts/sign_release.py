import argparse
import hashlib
from getpass import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.updates.manifest import UpdateManifest
from src.updates.public_key import PUBLIC_KEY_HEX
from src.updates.verification import verify_executable
from src.version import APP_VERSION

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_KEY = Path.home() / ".autopress-signing" / "release_private.pem"


def create_manifest(
    executable: Path,
    version: str,
) -> UpdateManifest:
    if executable.name != "AutoPress.exe":
        raise ValueError("Expected AutoPress.exe")

    digest = hashlib.sha256()
    size = 0

    with executable.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            size += len(chunk)

            if size > 200 * 1024 * 1024:
                raise ValueError("Executable exceeds size limit")

            digest.update(chunk)

    return UpdateManifest(
        version=version,
        size=size,
        sha256=digest.hexdigest(),
    )


def sign_manifest(
    manifest: UpdateManifest,
    key: Ed25519PrivateKey,
) -> tuple[bytes, bytes]:
    data = manifest.model_dump_json(indent=2).encode("utf-8")
    signature = key.sign(data)

    key.public_key().verify(signature, data)

    return data, signature


def main() -> None:
    parser = argparse.ArgumentParser(description="Sign an AutoPress release")

    parser.add_argument(
        "--exe",
        type=Path,
        default=ROOT / "dist" / "AutoPress.exe",
    )

    args = parser.parse_args()
    executable = args.exe.resolve()

    if not executable.is_file():
        raise SystemExit(f"Executable not found: {executable}")

    if not PRIVATE_KEY.is_file():
        raise SystemExit("Private signing key not found")

    manifest = create_manifest(executable, APP_VERSION)

    password = getpass("Private key password: ")

    try:
        key = serialization.load_pem_private_key(
            PRIVATE_KEY.read_bytes(),
            password=password.encode("utf-8"),
        )
    except (ValueError, TypeError) as error:
        raise SystemExit("Unable to unlock private key") from error

    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("Expected Ed25519 private key")

    if key.public_key().public_bytes_raw().hex() != PUBLIC_KEY_HEX:
        raise SystemExit("Private and embedded public keys do not match")

    data, signature = sign_manifest(manifest, key)

    verify_executable(executable, manifest)

    manifest_path = executable.parent / "update.json"
    signature_path = executable.parent / "update.sig"

    manifest_path.write_bytes(data)
    signature_path.write_bytes(signature)

    print(f"Version: {manifest.version}")
    print(f"Executable: {executable}")
    print(f"Size: {manifest.size:,} bytes")
    print(f"SHA-256: {manifest.sha256}")
    print(f"Manifest: {manifest_path}")
    print(f"Signature: {signature_path}")
    print("Release signed successfully")


if __name__ == "__main__":
    main()
