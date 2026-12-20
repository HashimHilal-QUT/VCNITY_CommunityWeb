"""Safely bootstrap a VCNITY administrator without overwriting existing accounts."""
import getpass
import os
from datetime import datetime, timezone
from uuid import uuid4

import bcrypt
from azure.core.exceptions import ResourceExistsError
from azure.data.tables import TableServiceClient


def main():
    print("VCNITY Administrator Setup")
    connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING") or getpass.getpass(
        "Azure Storage connection string: "
    )
    default_community = os.getenv("COMMUNITY_ID", "VCNITY")
    community_id = input(f"Community ID [{default_community}]: ").strip() or default_community
    email = input("Administrator email: ").strip().lower()
    full_name = input("Administrator full name: ").strip()
    password = getpass.getpass("Administrator password: ")
    confirmation = getpass.getpass("Confirm password: ")

    if not connection_string or not email or not full_name:
        raise SystemExit("Connection string, email and full name are required.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(password) < 15 or len(password.encode("utf-8")) > 72:
        raise SystemExit("Use at least 15 characters and no more than 72 UTF-8 bytes.")

    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": community_id,
        "RowKey": email,
        "user_id": str(uuid4()),
        "email": email,
        "full_name": full_name,
        "role": "admin",
        "status": "approved",
        "auth_method": "password",
        "password_hash": bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8"),
        "password_reset_required": False,
        "created_at": now,
        "updated_at": now,
    }

    with TableServiceClient.from_connection_string(connection_string) as service:
        table = service.create_table_if_not_exists("UserAccounts")
        try:
            table.create_entity(entity)
        except ResourceExistsError:
            raise SystemExit("Account already exists. No changes made.")

    print(f"Administrator {email} created in community {community_id}.")
    print("Sign in using your chosen password.")


if __name__ == "__main__":
    main()
