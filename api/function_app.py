"""VCNITY Safer Digital Community Hub backend.

FastAPI backend for Vercel.
Storage: Azure Tables + Azure Blob Storage.
Auth: simple random Session ID stored in Azure Table.
"""

import base64
import json
import mimetypes
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
import bcrypt
from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, ResourceModifiedError
from azure.data.tables import TableServiceClient
from azure.storage.blob import BlobServiceClient, ContentSettings
from pymongo import MongoClient

from api.local_media import LocalBlobService
from api.mongo_storage import MongoBlobService, MongoTable

app = FastAPI(title="VCNITY Community Hub API", docs_url=None, redoc_url=None, openapi_url=None)


class ApiRequest:
    """Narrow adapter preserving the existing synchronous business logic."""

    def __init__(self, request: Request, raw_body: bytes):
        self.method = request.method
        self.headers = request.headers
        self.params = request.query_params
        self.route_params = request.path_params
        self._body = raw_body

    def get_json(self):
        return json.loads(self._body)


def route(*, route: str, methods: List[str]):
    """Register each existing API endpoint under its original /api path."""
    def decorate(handler):
        async def endpoint(request: Request):
            try:
                raw_body = await request.body()
                response = await run_in_threadpool(handler, ApiRequest(request, raw_body))
            except Exception:
                # Never return storage credentials or internal exceptions to a client.
                response = fail("Unable to complete request.", 503)
            response.headers["Cache-Control"] = "no-store"
            return response

        app.add_api_route("/api/" + route, endpoint, methods=methods, name=handler.__name__)
        return handler
    return decorate

COMMUNITY_ID = os.getenv("COMMUNITY_ID", "VCNITY")
SESSION_HOURS = 8

TABLE_USERS = "UserAccounts"
TABLE_SESSIONS = "Sessions"
TABLE_MEMBERS = "MemberProfiles"
TABLE_EVENTS = "Events"
TABLE_KNOWLEDGE = "BlogPosts"
BLOB_IMAGES = "images"
BLOB_SITE_IMAGES = "site-images"

ROLE_ADMIN = "admin"
ROLE_CONTRIBUTOR = "contributor"
ROLE_READER = "reader"  # Backwards compatibility for existing reader accounts.
ROLE_MEMBER = "member"
USER_ROLES = {
    ROLE_ADMIN,
    ROLE_CONTRIBUTOR,
    ROLE_MEMBER,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_text() -> str:
    return utc_now().isoformat()


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def normalize_email(email: str) -> str:
    return clean(email).lower()


def validate_image_url(value: Any) -> str:
    image_url = clean(value)
    if not image_url:
        return ""
    parsed = urlsplit(image_url)
    if (parsed.scheme.lower() in ("http", "https") and parsed.netloc
            and parsed.username is None and parsed.password is None):
        return image_url
    if (not parsed.scheme and image_url.startswith("/") and not image_url.startswith("//")
            and "\\" not in image_url):
        return image_url
    raise ValueError("Use an HTTPS image URL or a site-relative path such as /assets/image.jpg.")


def read_local_setting(key: str) -> Optional[str]:
    path = Path(__file__).resolve().parent / "local.settings.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        value = data.get("Values", {}).get(key)
        return value if value else None
    except Exception:
        return None


def get_setting(key: str) -> str:
    value = os.environ.get(key) or read_local_setting(key)
    if not value:
        raise RuntimeError(f"Missing required setting: {key}")
    return value


def storage_backend() -> str:
    backend = (os.environ.get("STORAGE_BACKEND") or read_local_setting("STORAGE_BACKEND") or "azure").strip().lower()
    if backend not in ("azure", "mongodb"):
        raise ValueError("STORAGE_BACKEND must be 'azure' or 'mongodb'.")
    return backend


def media_backend() -> str:
    default = "mongodb" if storage_backend() == "mongodb" else "azure"
    backend = (os.environ.get("MEDIA_BACKEND") or read_local_setting("MEDIA_BACKEND") or default).strip().lower()
    if backend not in ("azure", "mongodb", "filesystem"):
        raise ValueError("MEDIA_BACKEND must be 'azure', 'mongodb' or 'filesystem'.")
    return backend


def storage_connection() -> str:
    return get_setting("AZURE_STORAGE_CONNECTION_STRING")


_table_service: Optional[TableServiceClient] = None
_blob_service: Optional[BlobServiceClient] = None
_mongo_client: Optional[MongoClient] = None


def mongo_database():
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(get_setting("MONGODB_URI"), serverSelectionTimeoutMS=5000)
    database_name = (
        os.environ.get("MONGODB_DATABASE")
        or read_local_setting("MONGODB_DATABASE")
        or "vcnity"
    )
    return _mongo_client[database_name]


def table_service() -> TableServiceClient:
    global _table_service
    if _table_service is None:
        _table_service = TableServiceClient.from_connection_string(storage_connection())
    return _table_service


def blob_service() -> Any:
    global _blob_service
    backend = media_backend()
    if backend == "mongodb":
        return MongoBlobService(mongo_database())
    if backend == "filesystem":
        media_root = (
            os.environ.get("LOCAL_MEDIA_DIR")
            or read_local_setting("LOCAL_MEDIA_DIR")
            or str(Path(__file__).resolve().parent.parent / ".local-media")
        )
        return LocalBlobService(Path(media_root))
    if _blob_service is None:
        _blob_service = BlobServiceClient.from_connection_string(storage_connection())
    return _blob_service


def table(name: str):
    if storage_backend() == "mongodb":
        return MongoTable(mongo_database()[name])
    service = table_service()
    try:
        service.create_table(name)
    except ResourceExistsError:
        pass
    return service.get_table_client(name)


def json_response(payload: Dict[str, Any], status: int = 200) -> Response:
    return Response(
        json.dumps(payload, default=str),
        status_code=status,
        media_type="application/json",
    )


def ok(data: Any = None, message: str = "OK", status: int = 200) -> Response:
    return json_response({"success": True, "message": message, "data": data if data is not None else []}, status)


def fail(message: str, status: int = 400) -> Response:
    return json_response({"success": False, "message": message, "data": None}, status)


def body(req: ApiRequest) -> Dict[str, Any]:
    try:
        data = req.get_json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def remove_storage_keys(entity: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(entity)
    item.pop("PartitionKey", None)
    item.pop("RowKey", None)
    item.pop("password_hash", None)
    return item


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def get_user(email: str) -> Optional[Dict[str, Any]]:
    email = normalize_email(email)
    if not email:
        return None
    try:
        return dict(table(TABLE_USERS).get_entity(partition_key=COMMUNITY_ID, row_key=email))
    except ResourceNotFoundError:
        return None


def validate_registration(email: Any, full_name: Any, password: Any):
    email = normalize_email(email)
    full_name = clean(full_name)
    # Permit all normal email domains while rejecting Azure Table key delimiters.
    email_pattern = r"[A-Za-z0-9.!$%&'*+=^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?"
    if len(email) > 254 or not re.fullmatch(email_pattern, email) or "." not in email.rsplit("@", 1)[-1]:
        raise ValueError("Enter a valid email address.")
    if not full_name or len(full_name) > 150:
        raise ValueError("Full name is required (maximum 150 characters).")
    if not isinstance(password, str) or len(password) < 15 or len(password.encode("utf-8")) > 72:
        raise ValueError("Use at least 15 characters and at most 72 UTF-8 bytes for your password.")
    return email, full_name, password


def normalize_user_role(value: Any) -> str:
    role = clean(value).lower()
    if role == ROLE_READER:
        return ROLE_MEMBER
    return role if role in USER_ROLES else ROLE_MEMBER


def approved_role(value: Any) -> str:
    role = clean(value).lower()
    if role not in USER_ROLES:
        raise ValueError("Choose Administrator, Contributor or Member.")
    return role


def save_user(email: str, full_name: str, password: str, role: str = ROLE_MEMBER,
              status: str = "approved") -> Dict[str, Any]:
    email, full_name, password = validate_registration(email, full_name, password)
    if status == "pending":
        role = ""  # No role until an administrator approves the request.
    elif status == "approved":
        role = approved_role(role)
    else:
        raise ValueError("Invalid account status.")
    now = utc_now_text()
    entity = {
        "PartitionKey": COMMUNITY_ID,
        "RowKey": email,
        "user_id": str(uuid4()),
        "email": email,
        "full_name": full_name,
        "role": role,
        "status": status,
        "auth_method": "password",
        "password_hash": hash_password(password),
        "created_at": now,
        "updated_at": now,
    }
    # Never overwrite an existing login, including an administrator account.
    table(TABLE_USERS).create_entity(entity)
    return entity


def member_status_to_user_status(value: Any) -> str:
    status = clean(value).lower()
    if status in ("active", "approved", ""):
        return "approved"
    if status == "inactive":
        return "suspended"
    return status

def delete_sessions_for_email(
    email: str,
) -> None:

    email = normalize_email(email)

    if not email:
        return

    sessions_table = table(
        TABLE_SESSIONS
    )

    rows = sessions_table.query_entities(
        query_filter=(
            "PartitionKey eq @partition "
            "and email eq @email"
        ),
        parameters={
            "partition": COMMUNITY_ID,
            "email": email,
        },
    )

    for session in rows:
        try:
            sessions_table.delete_entity(
                partition_key=COMMUNITY_ID,
                row_key=session["RowKey"],
            )
        except ResourceNotFoundError:
            pass
        
def sync_member_user(
    member: Dict[str, Any],
    previous_email: str = "",
    previous_mobile: str = "",
) -> Optional[Dict[str, Any]]:
    # Profiles are distinct from login accounts. Never derive passwords from mobile numbers.
    email = normalize_email(member.get("email", ""))
    existing = get_user(email)
    if not existing or clean(existing.get("status")) not in ("approved", "suspended"):
        return None  # Registration still requires explicit administrator approval.
    if existing.get("linked_member_id") and existing["linked_member_id"] != member.get("member_id"):
        raise ValueError("This account is already linked to another member profile.")
    changes = {
        "PartitionKey": COMMUNITY_ID,
        "RowKey": email,
        "full_name": clean(member.get("full_name")) or existing.get("full_name", email),
        "mobile": clean(member.get("mobile")),
        "role": normalize_user_role(member.get("role")),
        "status": member_status_to_user_status(member.get("status")),
        "linked_member_id": clean(member.get("member_id")),
        "updated_at": utc_now_text(),
    }
    # Merge only profile metadata; the registered password hash is untouched.
    table(TABLE_USERS).update_entity(changes)
    return {**existing, **changes}


def create_session(user: Dict[str, Any], req: ApiRequest) -> Dict[str, Any]:
    session_id = secrets.token_urlsafe(32)
    role = normalize_user_role(user.get("role"))
    entity = {
        "PartitionKey": COMMUNITY_ID,
        "RowKey": session_id,
        "session_id": session_id,
        "email": normalize_email(user.get("email") or user.get("RowKey")),
        "user_id": clean(user.get("user_id")),
        "full_name": clean(user.get("full_name")),
        "role": role,
        "status": clean(user.get("status") or "approved"),
        "created_at": utc_now_text(),
        "expires_at": (utc_now() + timedelta(hours=SESSION_HOURS)).isoformat(),
        "revoked": False,
        "ip_address": req.headers.get("X-Forwarded-For", ""),
        "user_agent": req.headers.get("User-Agent", ""),
    }
    table(TABLE_SESSIONS).upsert_entity(entity)
    return entity


def session_id_from_req(req: ApiRequest) -> str:
    session_id = clean(req.headers.get("X-Session-Id") or req.headers.get("x-session-id"))
    if session_id:
        return session_id
    auth = clean(req.headers.get("Authorization") or req.headers.get("authorization"))
    if auth.lower().startswith("session "):
        return auth.split(" ", 1)[1].strip()
    return ""


def current_user(req: ApiRequest) -> Optional[Dict[str, Any]]:
    sid = session_id_from_req(req)
    if not sid:
        return None
    try:
        session = dict(table(TABLE_SESSIONS).get_entity(partition_key=COMMUNITY_ID, row_key=sid))
    except ResourceNotFoundError:
        return None
    if session.get("revoked"):
        return None
    if clean(session.get("status")) != "approved":
        return None
    try:
        expires = datetime.fromisoformat(clean(session.get("expires_at")))
        if utc_now() >= expires:
            return None
    except Exception:
        return None
    user = get_user(session.get("email", ""))
    if not user or clean(user.get("status")) != "approved":
        return None
    if clean(user.get("user_id")) != clean(session.get("user_id")):
        return None
    role = normalize_user_role(user.get("role"))
    return {
        "email": normalize_email(user.get("email") or session.get("email")),
        "user_id": clean(user.get("user_id") or session.get("user_id")),
        "full_name": clean(user.get("full_name") or session.get("full_name")),
        "role": role,
        "session_id": sid,
    }

def require_login(req: ApiRequest) -> Dict[str, Any]:
    user = current_user(req)
    if not user:
        raise PermissionError("Login required")
    return user


def require_role(req: ApiRequest, allowed: Iterable[str]) -> Dict[str, Any]:
    user = require_login(req)
    allowed_set = {r.lower() for r in allowed}
    role = user.get("role", "").lower()
    if role not in allowed_set:
        raise PermissionError("Role not allowed")
    return user


def list_table_rows(table_name: str) -> List[Dict[str, Any]]:
    rows = table(table_name).query_entities(
        query_filter="PartitionKey eq @partition",
        parameters={"partition": COMMUNITY_ID},
    )
    return [dict(row) for row in rows]


def contains(field: Any, value: str) -> bool:
    value = clean(value).lower()
    if not value:
        return True
    return value in clean(field).lower()


def public_member(profile: Dict[str, Any]) -> Dict[str, Any]:
    item = remove_storage_keys(profile)
    if not bool(item.get("show_email", True)):
        item["email"] = ""
    if not bool(item.get("show_mobile", False)):
        item["mobile"] = ""
    return item


def content_rows(table_name: str, category: str = "") -> List[Dict[str, Any]]:
    rows = [remove_storage_keys(row) for row in list_table_rows(table_name)]
    rows = [row for row in rows if clean(row.get("status") or "published") == "published"]
    if category:
        rows = [row for row in rows if clean(row.get("category")) in ("", category)]
    rows.sort(key=lambda x: clean(x.get("event_date") or x.get("created_at")), reverse=True)
    return rows


def get_table_item(table_name: str, item_id: str) -> Dict[str, Any]:
    item_id = clean(item_id)
    if not item_id:
        raise ValueError("Item id is required.")
    try:
        return dict(table(table_name).get_entity(partition_key=COMMUNITY_ID, row_key=item_id))
    except ResourceNotFoundError:
        raise ValueError("Item not found.")


def create_content(req: ApiRequest, table_name: str, category: str, user: Dict[str, Any]) -> Dict[str, Any]:
    data = body(req)
    item_id = clean(data.get("id")) or str(uuid4())
    entity = {
        "PartitionKey": COMMUNITY_ID,
        "RowKey": item_id,
        "id": item_id,
        "title": clean(data.get("title")),
        "summary": clean(data.get("summary")),
        "body": clean(data.get("body") or data.get("description")),
        "category": category,
        "tags": clean(data.get("tags")),
        "event_date": clean(data.get("event_date")),
        "venue": clean(data.get("venue")),
        "city": clean(data.get("city")),
        "cover_image_url": clean(data.get("cover_image_url")),
        "status": clean(data.get("status") or "published"),
        "created_by": user.get("email", ""),
        "created_at": utc_now_text(),
        "updated_at": utc_now_text(),
    }
    entity["cover_image_url"] = validate_image_url(entity["cover_image_url"])
    if not entity["title"]:
        raise ValueError("Title is required.")
    table(table_name).upsert_entity(entity)
    return remove_storage_keys(entity)


def update_content(req: ApiRequest, table_name: str, item_id: str, category: str) -> Dict[str, Any]:
    data = body(req)
    entity = get_table_item(table_name, item_id)
    editable = [
        "title",
        "summary",
        "body",
        "description",
        "tags",
        "event_date",
        "venue",
        "city",
        "cover_image_url",
        "status",
    ]
    for key in editable:
        if key in data:
            target = "body" if key == "description" else key
            entity[target] = (
                validate_image_url(data.get(key))
                if key == "cover_image_url"
                else clean(data.get(key))
            )
    entity["category"] = category
    entity["updated_at"] = utc_now_text()
    if not clean(entity.get("title")):
        raise ValueError("Title is required.")
    table(table_name).upsert_entity(entity)
    return remove_storage_keys(entity)


def delete_item(table_name: str, item_id: str) -> None:
    item_id = clean(item_id)
    if not item_id:
        raise ValueError("Item id is required.")
    try:
        table(table_name).delete_entity(partition_key=COMMUNITY_ID, row_key=item_id)
    except ResourceNotFoundError:
        raise ValueError("Item not found.")


def upsert_member(
    data: Dict[str, Any],
    member_id: str = "",
) -> Dict[str, Any]:

    member_id = (
        clean(member_id or data.get("member_id"))
        or str(uuid4())
    )

    # -------------------------------------------------
    # Load the EXISTING profile BEFORE changing anything.
    # This is critical for detecting email/mobile changes.
    # -------------------------------------------------
    existing: Dict[str, Any] = {}

    try:
        existing = get_table_item(
            TABLE_MEMBERS,
            member_id,
        )
    except ValueError:
        pass

    # Capture previous credentials BEFORE constructing
    # or saving the updated member profile.
    previous_email = normalize_email(
        existing.get("email", "")
    )

    previous_mobile = clean(
        existing.get("mobile", "")
    )

    # -------------------------------------------------
    # Build updated member entity
    # -------------------------------------------------
    entity = {
        **existing,

        "PartitionKey": COMMUNITY_ID,
        "RowKey": member_id,

        "member_id": member_id,

        "full_name": clean(
            data.get(
                "full_name",
                existing.get("full_name", ""),
            )
        ),

        "email": normalize_email(
            data.get(
                "email",
                existing.get("email", ""),
            )
        ),

        "mobile": clean(
            data.get(
                "mobile",
                existing.get("mobile", ""),
            )
        ),

        "city": clean(
            data.get(
                "city",
                existing.get("city", ""),
            )
        ),

        "country": clean(
            data.get(
                "country",
                existing.get("country", ""),
            )
        ),

        "degree": clean(
            data.get(
                "degree",
                existing.get("degree", ""),
            )
        ),

        "department": clean(
            data.get(
                "department",
                existing.get("department", ""),
            )
        ),

        "graduation_year": clean(
            data.get(
                "graduation_year",
                existing.get("graduation_year", ""),
            )
        ),

        "current_company": clean(
            data.get(
                "current_company",
                existing.get("current_company", ""),
            )
        ),

        "current_position": clean(
            data.get(
                "current_position",
                existing.get("current_position", ""),
            )
        ),

        "industry": clean(
            data.get(
                "industry",
                existing.get("industry", ""),
            )
        ),

        "linkedin_url": clean(
            data.get(
                "linkedin_url",
                existing.get("linkedin_url", ""),
            )
        ),

        "bio": clean(
            data.get(
                "bio",
                existing.get("bio", ""),
            )
        ),

        "skills": clean(
            data.get(
                "skills",
                existing.get("skills", ""),
            )
        ),

        "profile_image_url": clean(
            data.get(
                "profile_image_url",
                existing.get("profile_image_url", ""),
            )
        ),

        "role": normalize_user_role(
            data.get(
                "role",
                existing.get(
                    "role",
                    ROLE_MEMBER,
                ),
            )
        ),

        "status": clean(
            data.get(
                "status",
                existing.get(
                    "status",
                    "active",
                ),
            )
            or "active"
        ),

        "visibility": clean(
            data.get(
                "visibility",
                existing.get(
                    "visibility",
                    "visible",
                ),
            )
            or "visible"
        ),

        "show_email": bool(
            data.get(
                "show_email",
                existing.get(
                    "show_email",
                    True,
                ),
            )
        ),

        "show_mobile": bool(
            data.get(
                "show_mobile",
                existing.get(
                    "show_mobile",
                    False,
                ),
            )
        ),

        "created_at": (
            clean(existing.get("created_at"))
            or utc_now_text()
        ),

        "updated_at": utc_now_text(),
    }
    entity["profile_image_url"] = validate_image_url(entity["profile_image_url"])

    if not entity["full_name"]:
        raise ValueError(
            "Full name is required."
        )

    if not entity["email"]:
        raise ValueError(
            "Email is required."
        )

    # An existing login identity cannot be moved or overwritten by editing a profile.
    if previous_email and previous_email != entity["email"] and get_user(previous_email):
        raise ValueError("The email of a linked login account cannot be changed here.")
    linked = get_user(entity["email"])
    if linked and linked.get("linked_member_id") and linked["linked_member_id"] != member_id:
        raise ValueError("This account is already linked to another member profile.")

    # -------------------------------------------------
    # Save updated member profile
    # -------------------------------------------------
    table(TABLE_MEMBERS).upsert_entity(entity)

    # -------------------------------------------------
    # Synchronise login account.
    #
    # IMPORTANT:
    # previous_email and previous_mobile were captured
    # before the profile was updated.
    # -------------------------------------------------
    sync_member_user(
        entity,
        previous_email=previous_email,
        previous_mobile=previous_mobile,
    )

    return public_member(entity)

def delete_member_and_user(member_id: str) -> None:
    member_id = clean(member_id)

    if not member_id:
        raise ValueError("Member id is required.")

    try:
        profile = dict(
            table(TABLE_MEMBERS).get_entity(
                partition_key=COMMUNITY_ID,
                row_key=member_id,
            )
        )
    except ResourceNotFoundError:
        raise ValueError("Member not found.")

    email = normalize_email(
        profile.get("email", "")
    )

    # Delete profile
    table(TABLE_MEMBERS).delete_entity(
        partition_key=COMMUNITY_ID,
        row_key=member_id,
    )

    # Delete only a login actually linked to this profile; unrelated registrations remain intact.
    linked = get_user(email) if email else None
    if linked and linked.get("linked_member_id") == member_id:
        try:
            table(TABLE_USERS).delete_entity(
                partition_key=COMMUNITY_ID,
                row_key=email,
            )
        except ResourceNotFoundError:
            pass

        # Delete sessions
        delete_sessions_for_email(email)

@route(route="health", methods=["GET"])
def health(req: ApiRequest) -> Response:
    return ok(
        {
            "version": "vcnity-dev-v1",
            "community_id": COMMUNITY_ID
        },
        "VCNITY Community Hub API is running"
    )


@route(route="register", methods=["POST"])
def register(req: ApiRequest) -> Response:
    try:
        data = body(req)
        save_user(data.get("email", ""), data.get("full_name", ""), data.get("password", ""), status="pending")
        return ok({"status": "pending"}, "Registration submitted. An administrator must approve your account before you can sign in.", 201)
    except ResourceExistsError:
        return fail("An account or registration request already exists for this email.", 409)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete registration.", 503)


@route(route="registrations", methods=["GET"])
def registrations(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN])
        rows = list_table_rows(TABLE_USERS)
        pending = [
            {"email": row.get("email", ""), "full_name": row.get("full_name", ""),
             "status": "pending", "created_at": row.get("created_at", "")}
            for row in rows if row.get("status") == "pending"
        ]
        pending.sort(key=lambda row: row["created_at"])
        return ok(pending, "Pending registrations loaded.")
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except Exception:
        return fail("Unable to load registrations.", 503)


@route(route="registrations/review", methods=["POST"])
def review_registration(req: ApiRequest) -> Response:
    try:
        reviewer = require_role(req, [ROLE_ADMIN])
        data = body(req)
        email = normalize_email(data.get("email"))
        decision = clean(data.get("decision"))
        if not email or decision not in ("approve", "reject"):
            raise ValueError("Select a registration and choose approve or reject.")
        role = approved_role(data.get("role")) if decision == "approve" else ""
        users_table = table(TABLE_USERS)
        entity = users_table.get_entity(partition_key=COMMUNITY_ID, row_key=email)
        if entity.get("status") != "pending":
            return fail("This request is no longer pending.", 409)
        now = utc_now_text()
        changes = {
            "PartitionKey": COMMUNITY_ID,
            "RowKey": email,
            "role": role,
            "status": "approved" if decision == "approve" else "rejected",
            "reviewed_by": reviewer.get("email", ""),
            "reviewed_at": now,
            "updated_at": now,
        }
        # ETag prevents two administrators from reviewing the same request concurrently.
        users_table.update_entity(changes, etag=entity.metadata["etag"],
                                  match_condition=MatchConditions.IfNotModified)
        return ok({"email": email, "status": changes["status"], "role": role},
                  "Account approved." if decision == "approve" else "Registration rejected.")
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ResourceNotFoundError:
        return fail("Registration not found.", 404)
    except ResourceModifiedError:
        return fail("The request changed. Refresh the list and try again.", 409)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to review registration.", 503)


@route(route="auth/login", methods=["POST"])
def login(req: ApiRequest) -> Response:
    data = body(req)
    user = get_user(data.get("email", ""))
    if not user or not verify_password(data.get("password", ""), clean(user.get("password_hash"))):
        return fail("Invalid email or password.", 401)
    if clean(user.get("status")) != "approved":
        message = "Your registration is awaiting administrator approval." if user.get("status") == "pending" else "Your account is not approved for access."
        return fail(message, 403)
    session = create_session(user, req)
    safe_user = remove_storage_keys(user)
    safe_user["role"] = normalize_user_role(user.get("role"))
    return ok(
        {
            "session_id": session["session_id"],
            "user": safe_user,
        },
        "Login successful.",
    )


@route(route="auth/logout", methods=["POST"])
def logout(req: ApiRequest) -> Response:
    sid = session_id_from_req(req)
    if sid:
        try:
            t = table(TABLE_SESSIONS)
            session = dict(t.get_entity(partition_key=COMMUNITY_ID, row_key=sid))
            session["revoked"] = True
            session["revoked_at"] = utc_now_text()
            t.upsert_entity(session)
        except ResourceNotFoundError:
            pass
    return ok({}, "Logged out.")


@route(route="auth/me", methods=["GET"])
def session(req: ApiRequest) -> Response:
    user = current_user(req)
    if not user:
        return fail("Login required", 401)
    return ok(user, "Session active.")


@route(route="events", methods=["GET", "POST"])
def events(req: ApiRequest) -> Response:
    try:
        if req.method == "GET":
            return ok(content_rows(TABLE_EVENTS, "event"), "Events loaded.")
        user = require_role(req, [ROLE_ADMIN, ROLE_CONTRIBUTOR])
        return ok(create_content(req, TABLE_EVENTS, "event", user), "Event created.", 201)
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="events/{item_id}", methods=["PUT", "DELETE"])
def event_item(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN, ROLE_CONTRIBUTOR])
        item_id = req.route_params.get("item_id", "")
        if req.method == "DELETE":
            delete_item(TABLE_EVENTS, item_id)
            return ok({}, "Event deleted.")
        return ok(update_content(req, TABLE_EVENTS, item_id, "event"), "Event updated.")
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="knowledge", methods=["GET", "POST"])
def knowledge(req: ApiRequest) -> Response:
    try:
        if req.method == "GET":
            require_login(req)
            return ok(content_rows(TABLE_KNOWLEDGE, "knowledge"), "Knowledge loaded.")
        user = require_role(req, [ROLE_ADMIN, ROLE_CONTRIBUTOR])
        return ok(create_content(req, TABLE_KNOWLEDGE, "knowledge", user), "Knowledge article created.", 201)
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="knowledge/{item_id}", methods=["PUT", "DELETE"])
def knowledge_item(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN, ROLE_CONTRIBUTOR])
        item_id = req.route_params.get("item_id", "")
        if req.method == "DELETE":
            delete_item(TABLE_KNOWLEDGE, item_id)
            return ok({}, "Knowledge article deleted.")
        return ok(update_content(req, TABLE_KNOWLEDGE, item_id, "knowledge"), "Knowledge article updated.")
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="members", methods=["GET", "POST"])
def members(req: ApiRequest) -> Response:
    try:
        if req.method == "GET":
            user = require_login(req)
            p = req.params
            admin_view = p.get("admin") == "1" and user.get("role") == ROLE_ADMIN
            rows = []
            for profile in list_table_rows(TABLE_MEMBERS):
                status = clean(profile.get("status") or "active")
                visibility = clean(profile.get("visibility") or "visible")
                if not admin_view and (status not in ("", "active") or visibility not in ("", "visible")):
                    continue
                if not contains(profile.get("full_name"), p.get("name", "")):
                    continue
                if not contains(profile.get("city"), p.get("city", "")):
                    continue
                if not contains(profile.get("country"), p.get("country", "")):
                    continue
                if not contains(profile.get("degree"), p.get("degree", "")):
                    continue
                if not contains(profile.get("department"), p.get("department", "")):
                    continue
                if not contains(profile.get("graduation_year"), p.get("graduation_year", "")):
                    continue
                if not contains(profile.get("current_company"), p.get("company", "")):
                    continue
                if not contains(profile.get("skills"), p.get("skills", "")):
                    continue
                rows.append(remove_storage_keys(profile) if admin_view else public_member(profile))
            rows.sort(key=lambda x: clean(x.get("full_name")).lower())
            return ok(rows, "Members loaded.")

        require_role(req, [ROLE_ADMIN])
        return ok(upsert_member(body(req)), "Member profile saved.", 201)
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="members/{member_id}", methods=["PUT", "DELETE"])
def member_item(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN])

        member_id = req.route_params.get("member_id", "")

        if req.method == "DELETE":
            delete_member_and_user(member_id)
            return ok(
                {},
                "Member profile and linked account deleted."
            )

        return ok(
            upsert_member(body(req), member_id),
            "Member profile updated."
        )

    except PermissionError as e:
        return fail(
            str(e),
            401 if str(e) == "Login required" else 403,
        )

    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)

@route(route="media/upload", methods=["POST"])
def upload(req: ApiRequest) -> Response:
    try:
        require_login(req)
        data = body(req)
        file_name = clean(data.get("file_name") or "upload.png")
        encoded = clean(data.get("content_base64"))
        if not encoded:
            raise ValueError("content_base64 is required.")
        if "," in encoded:
            encoded = encoded.split(",", 1)[1]
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 3 * 1024 * 1024:
            return fail("Image exceeds the 3 MiB upload limit.", 413)
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", file_name)
        blob_name = f"{uuid4()}-{safe_name}"
        service = blob_service()
        try:
            service.create_container(BLOB_IMAGES)
        except ResourceExistsError:
            pass
        content_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
        blob = service.get_blob_client(container=BLOB_IMAGES, blob=blob_name)
        blob.upload_blob(raw, overwrite=True, content_settings=ContentSettings(content_type=content_type))
        return ok({"url": blob.url, "blob_name": blob_name}, "Image uploaded.", 201)
    except PermissionError as e:
        return fail(str(e), 401)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="media/{container}/{blob_name}", methods=["GET"])
def uploaded_media(req: ApiRequest) -> Response:
    container = clean(req.route_params.get("container", ""))
    blob_name = clean(req.route_params.get("blob_name", ""))
    if container not in (BLOB_IMAGES, BLOB_SITE_IMAGES) or media_backend() == "azure":
        return fail("Image not found.", 404)
    try:
        blob = blob_service().get_blob_client(container=container, blob=blob_name)
        raw = blob.download_blob().readall()
        content_type = mimetypes.guess_type(blob_name)[0] or "application/octet-stream"
        return Response(raw, status_code=200, media_type=content_type)
    except ResourceNotFoundError:
        return fail("Image not found.", 404)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to load image.", 503)


@route(route="site-image/{file_name}", methods=["GET"])
def site_image(req: ApiRequest) -> Response:
    try:
        file_name = re.sub(r"[^A-Za-z0-9_.-]", "_", clean(req.route_params.get("file_name", "")))
        if not file_name:
            return fail("Image name is required.", 400)
        blob = blob_service().get_blob_client(container=BLOB_SITE_IMAGES, blob=file_name)
        raw = blob.download_blob().readall()
        content_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
        return Response(raw, status_code=200, media_type=content_type)
    except ResourceNotFoundError:
        return fail("Site image not found.", 404)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


def admin_summary_response(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN])
        return ok(
            {
                "members": len(list_table_rows(TABLE_MEMBERS)),
                "events": len(list_table_rows(TABLE_EVENTS)),
                "knowledge": len(list_table_rows(TABLE_KNOWLEDGE)),
            },
            "Summary loaded.",
        )
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)


@route(route="dashboard/summary", methods=["GET"])
def dashboard_summary(req: ApiRequest) -> Response:
    return admin_summary_response(req)


@route(route="users", methods=["GET", "POST"])
def users(req: ApiRequest) -> Response:
    try:
        require_role(req, [ROLE_ADMIN])
        if req.method == "GET":
            return ok([remove_storage_keys(row) for row in list_table_rows(TABLE_USERS)], "Users loaded.")
        data = body(req)
        user = save_user(
            email=data.get("email", ""),
            full_name=data.get("full_name", ""),
            password=data.get("password", ""),
            role=data.get("role", ROLE_MEMBER),
            status="approved",
        )
        return ok(remove_storage_keys(user), "User created.", 201)
    except PermissionError as e:
        return fail(str(e), 401 if str(e) == "Login required" else 403)
    except ResourceExistsError:
        return fail("An account or registration request already exists for this email.", 409)
    except ValueError as e:
        return fail(str(e), 400)
    except Exception:
        return fail("Unable to complete request.", 503)
