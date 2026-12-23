"""Safely bootstrap a VCNITY administrator without overwriting existing accounts."""
import getpass
import os
from datetime import datetime, timezone
from uuid import uuid4

import bcrypt
from azure.core.exceptions import ResourceExistsError
from azure.data.tables import TableServiceClient
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

from api.mongo_storage import mongo_entity_id


def main():
    print("VCNITY Administrator Setup")
    storage_backend = os.getenv("STORAGE_BACKEND", "azure").strip().lower()
    default_community = os.getenv("COMMUNITY_ID", "VCNITY")
    community_id = input(f"Community ID [{default_community}]: ").strip() or default_community
    email = input("Administrator email: ").strip().lower()
    full_name = input("Administrator full name: ").strip()
    password = getpass.getpass("Administrator password: ")
    confirmation = getpass.getpass("Confirm password: ")

    if not email or not full_name:
        raise SystemExit("Email and full name are required.")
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

    if storage_backend == "mongodb":
        uri = os.getenv("MONGODB_URI") or getpass.getpass("MongoDB URI: ")
        if not uri:
            raise SystemExit("MONGODB_URI is required when STORAGE_BACKEND=mongodb.")
        database_name = os.getenv("MONGODB_DATABASE", "vcnity")
        mongo_entity = {
            **entity,
            "_id": mongo_entity_id(community_id, email),
            "_revision": 1,
        }
        try:
            with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
                client[database_name]["UserAccounts"].insert_one(mongo_entity)
        except DuplicateKeyError:
            raise SystemExit("Account already exists. No changes made.")
    elif storage_backend == "azure":
        connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING") or getpass.getpass(
            "Azure Storage connection string: "
        )
        if not connection_string:
            raise SystemExit("AZURE_STORAGE_CONNECTION_STRING is required.")
        with TableServiceClient.from_connection_string(connection_string) as service:
            table = service.create_table_if_not_exists("UserAccounts")
            try:
                table.create_entity(entity)
            except ResourceExistsError:
                raise SystemExit("Account already exists. No changes made.")
    else:
        raise SystemExit("STORAGE_BACKEND must be 'azure' or 'mongodb'.")

    print(f"Administrator {email} created in community {community_id}.")
    print("Sign in using your chosen password.")


if __name__ == "__main__":
    main()
