from getpass import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
KEY_DIRECTORY = Path.home() / ".autopress-signing"
PRIVATE_KEY = KEY_DIRECTORY / "release_private.pem"
PUBLIC_KEY = ROOT / "src" / "updates" / "public_key.py"


def main() -> None:
    if PRIVATE_KEY.exists() or PUBLIC_KEY.exists():
        raise SystemExit("Signing keys already exist. Refusing to overwrite.")

    password = getpass("Private key password: ")
    confirmation = getpass("Confirm password: ")

    if password != confirmation:
        raise SystemExit("Passwords do not match")

    if len(password) < 16:
        raise SystemExit("Password must contain at least 16 characters")

    key = Ed25519PrivateKey.generate()

    private_bytes = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )

    public_bytes = key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    KEY_DIRECTORY.mkdir(parents=True, exist_ok=True)

    with PRIVATE_KEY.open("xb") as file:
        file.write(private_bytes)

    with PUBLIC_KEY.open("x", encoding="utf-8") as file:
        file.write(f'PUBLIC_KEY_HEX = "{public_bytes.hex()}"\n')

    print(f"Private key saved to: {PRIVATE_KEY}")
    print(f"Public key saved to: {PUBLIC_KEY}")
    print("Signing keys generated successfully")


if __name__ == "__main__":
    main()
