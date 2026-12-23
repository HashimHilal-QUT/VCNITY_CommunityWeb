"""MongoDB adapters for the Azure Table and Blob operations used by the API."""

import json
from typing import Any, Dict, Iterable, Optional
from urllib.parse import quote

from gridfs import GridFSBucket
from gridfs.errors import NoFile
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError


def mongo_entity_id(partition_key: str, row_key: str) -> str:
    """Return a collision-safe MongoDB _id for an Azure-style entity key pair."""
    return json.dumps([partition_key, row_key], ensure_ascii=False, separators=(",", ":"))


class MongoEntity(dict):
    """Dictionary entity with the ETag metadata expected by registration review."""

    def __init__(self, document: Dict[str, Any]):
        item = dict(document)
        revision = item.pop("_revision", 1)
        item.pop("_id", None)
        super().__init__(item)
        self.metadata = {"etag": str(revision)}


class MongoTable:
    """Small Azure Table-compatible adapter backed by one MongoDB collection."""

    def __init__(self, collection: Collection):
        self.collection = collection

    def create_entity(self, entity: Dict[str, Any]) -> None:
        document = dict(entity)
        document["_id"] = mongo_entity_id(document["PartitionKey"], document["RowKey"])
        document["_revision"] = 1
        try:
            self.collection.insert_one(document)
        except DuplicateKeyError as error:
            raise ResourceExistsError("Entity already exists.") from error

    def get_entity(self, partition_key: str, row_key: str) -> MongoEntity:
        document = self.collection.find_one({"_id": mongo_entity_id(partition_key, row_key)})
        if document is None:
            raise ResourceNotFoundError("Entity not found.")
        return MongoEntity(document)

    def query_entities(
        self,
        query_filter: str,
        parameters: Dict[str, Any],
    ) -> Iterable[MongoEntity]:
        normalized_filter = " ".join(query_filter.split())
        if normalized_filter == "PartitionKey eq @partition":
            filters = {"PartitionKey": parameters["partition"]}
        elif normalized_filter == "PartitionKey eq @partition and email eq @email":
            filters = {
                "PartitionKey": parameters["partition"],
                "email": parameters["email"],
            }
        else:
            raise ValueError("This MongoDB adapter does not support the requested table query.")
        return [MongoEntity(document) for document in self.collection.find(filters)]

    def update_entity(
        self,
        entity: Dict[str, Any],
        etag: Optional[str] = None,
        match_condition: Any = None,
    ) -> None:
        values = dict(entity)
        partition_key = values["PartitionKey"]
        row_key = values["RowKey"]
        values.pop("_id", None)
        values.pop("_revision", None)
        filters: Dict[str, Any] = {"_id": mongo_entity_id(partition_key, row_key)}
        conditional = etag is not None and match_condition == MatchConditions.IfNotModified
        if conditional:
            filters["_revision"] = int(etag)
        result = self.collection.update_one(filters, {"$set": values, "$inc": {"_revision": 1}})
        if result.matched_count:
            return
        if self.collection.find_one({"_id": filters["_id"]}) is None:
            raise ResourceNotFoundError("Entity not found.")
        if conditional:
            raise ResourceModifiedError("Entity has changed.")
        raise ResourceNotFoundError("Entity not found.")

    def upsert_entity(self, entity: Dict[str, Any]) -> None:
        values = dict(entity)
        values.pop("_id", None)
        values.pop("_revision", None)
        entity_id = mongo_entity_id(values["PartitionKey"], values["RowKey"])
        self.collection.update_one(
            {"_id": entity_id},
            {"$set": values, "$inc": {"_revision": 1}},
            upsert=True,
        )

    def delete_entity(self, partition_key: str, row_key: str) -> None:
        result = self.collection.delete_one({"_id": mongo_entity_id(partition_key, row_key)})
        if not result.deleted_count:
            raise ResourceNotFoundError("Entity not found.")


class MongoBlobDownload:
    def __init__(self, stream: Any):
        self.stream = stream

    def readall(self) -> bytes:
        return self.stream.read()


class MongoBlobClient:
    def __init__(self, bucket: GridFSBucket, container: str, blob_name: str):
        self.bucket = bucket
        self.container = container
        self.blob_name = blob_name

    @property
    def url(self) -> str:
        return f"/api/media/{quote(self.container, safe='')}/{quote(self.blob_name, safe='')}"

    def upload_blob(self, data: bytes, overwrite: bool = False, content_settings: Any = None) -> None:
        existing = next(self.bucket.find({"_id": self.blob_name}), None)
        if existing is not None:
            if not overwrite:
                raise ResourceExistsError("Blob already exists.")
            self.bucket.delete(self.blob_name)
        content_type = getattr(content_settings, "content_type", None)
        self.bucket.upload_from_stream_with_id(
            self.blob_name,
            self.blob_name,
            data,
            metadata={"content_type": content_type} if content_type else None,
        )

    def download_blob(self) -> MongoBlobDownload:
        try:
            return MongoBlobDownload(self.bucket.open_download_stream(self.blob_name))
        except NoFile as error:
            raise ResourceNotFoundError("Blob not found.") from error


class MongoBlobService:
    """Store Azure Blob-compatible files in separate MongoDB GridFS buckets."""

    def __init__(self, database: Any):
        self.database = database
        self.buckets: Dict[str, GridFSBucket] = {}

    def create_container(self, container: str) -> None:
        # GridFS creates its backing collections when the first file is written.
        self._bucket(container)

    def get_blob_client(self, container: str, blob: str) -> MongoBlobClient:
        return MongoBlobClient(self._bucket(container), container, blob)

    def _bucket(self, container: str) -> GridFSBucket:
        if container not in self.buckets:
            self.buckets[container] = GridFSBucket(self.database, bucket_name=container)
        return self.buckets[container]
