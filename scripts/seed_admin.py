import sys
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.repositories.user_repository import UserRepository
from api.shared.password_utils import hash_password


USERS = [
    {
        "email": "admin@nust-alumni.org",
        "full_name": "NUST Alumni Admin",
        "role": "admin",
    },
    {
        "email": "contributor@nust-alumni.org",
        "full_name": "NUST Alumni Contributor",
        "role": "contributor",
    },
    {
        "email": "user@nust-alumni.org",
        "full_name": "NUST Alumni User",
        "role": "alumni",
    },
]


def seed_user(repo: UserRepository, email: str, full_name: str, role: str):
    existing = repo.get_user_by_email(email)

    if existing:
        print(f"EXISTS  {email} role={existing.get('role')}")
        return

    password = getpass(f"Set password for {email}: ")
    if not password:
        raise ValueError(f"Password cannot be empty for {email}.")

    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise ValueError(f"Passwords do not match for {email}.")

    repo.create_user(
        email=email,
        full_name=full_name,
        mobile="",
        role=role,
        status="approved",
        auth_method="password",
        password_hash=hash_password(password),
        linked_alumni_id="",
    )

    print(f"CREATED {email} role={role}")


def main():
    repo = UserRepository()

    for user in USERS:
        seed_user(
            repo=repo,
            **user,
        )


if __name__ == "__main__":
    main()