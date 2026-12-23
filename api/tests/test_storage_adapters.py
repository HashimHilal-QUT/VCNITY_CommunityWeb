"""Focused tests for MongoDB and local filesystem storage adapters."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from gridfs.errors import NoFile
from pymongo.errors import DuplicateKeyError

from api.local_media import LocalBlobService
from api.mongo_storage import MongoBlobClient, MongoTable


class MemoryCollection:
    def __init__(self):
        self.documents = {}

    def insert_one(self, document):
        if document["_id"] in self.documents:
            raise DuplicateKeyError("duplicate")
        self.documents[document["_id"]] = dict(document)

    def find_one(self, filters):
        for document in self.documents.values():
            if all(document.get(key) == value for key, value in filters.items()):
                return dict(document)
        return None

    def find(self, filters):
        return [
            dict(document)
            for document in self.documents.values()
            if all(document.get(key) == value for key, value in filters.items())
        ]

    def update_one(self, filters, update, upsert=False):
        document = self.find_one(filters)
        if document is None:
            if not upsert:
                return SimpleNamespace(matched_count=0)
            document = {"_id": filters["_id"]}
            self.documents[document["_id"]] = document
        else:
            document = self.documents[document["_id"]]
        document.update(update["$set"])
        for key, amount in update["$inc"].items():
            document[key] = document.get(key, 0) + amount
        return SimpleNamespace(matched_count=1)

    def delete_one(self, filters):
        document = self.find_one(filters)
        if document is None:
            return SimpleNamespace(deleted_count=0)
        del self.documents[document["_id"]]
        return SimpleNamespace(deleted_count=1)


class MongoTableTests(unittest.TestCase):
    def setUp(self):
        self.collection = MemoryCollection()
        self.table = MongoTable(self.collection)

    def test_create_get_query_and_duplicate(self):
        entity = {"PartitionKey": "VCNITY", "RowKey": "member@example.org", "email": "member@example.org"}
        self.table.create_entity(entity)

        stored = self.table.get_entity("VCNITY", "member@example.org")
        self.assertEqual(stored["email"], "member@example.org")
        self.assertEqual(stored.metadata["etag"], "1")
        self.assertNotIn("_id", stored)
        with self.assertRaises(ResourceExistsError):
            self.table.create_entity(entity)

        rows = self.table.query_entities(
            "PartitionKey eq @partition and email eq @email",
            {"partition": "VCNITY", "email": "member@example.org"},
        )
        self.assertEqual([row["RowKey"] for row in rows], ["member@example.org"])
        self.assertEqual(
            list(self.table.query_entities(
                "PartitionKey eq @partition",
                {"partition": "another-community"},
            )),
            [],
        )

    def test_conditional_update_and_missing_entity(self):
        self.table.create_entity({"PartitionKey": "VCNITY", "RowKey": "item-1", "status": "pending"})
        original = self.table.get_entity("VCNITY", "item-1")
        changes = {"PartitionKey": "VCNITY", "RowKey": "item-1", "status": "approved"}
        self.table.update_entity(
            changes,
            etag=original.metadata["etag"],
            match_condition=MatchConditions.IfNotModified,
        )

        updated = self.table.get_entity("VCNITY", "item-1")
        self.assertEqual(updated["status"], "approved")
        self.assertEqual(updated.metadata["etag"], "2")
        with self.assertRaises(ResourceModifiedError):
            self.table.update_entity(
                changes,
                etag=original.metadata["etag"],
                match_condition=MatchConditions.IfNotModified,
            )
        with self.assertRaises(ResourceNotFoundError):
            self.table.delete_entity("VCNITY", "missing")

    def test_upsert_creates_then_merges_entity(self):
        self.table.upsert_entity({
            "PartitionKey": "VCNITY",
            "RowKey": "event-1",
            "title": "Community event",
        })
        self.table.upsert_entity({
            "PartitionKey": "VCNITY",
            "RowKey": "event-1",
            "status": "draft",
        })
        entity = self.table.get_entity("VCNITY", "event-1")
        self.assertEqual(entity["title"], "Community event")
        self.assertEqual(entity["status"], "draft")
        self.assertEqual(entity.metadata["etag"], "2")


class MongoBlobTests(unittest.TestCase):
    def test_gridfs_upload_and_download(self):
        class FakeBucket:
            def find(self, filters):
                self.filters = filters
                return iter([])

            def upload_from_stream_with_id(self, blob_id, filename, data, metadata=None):
                self.blob_id = blob_id
                self.filename = filename
                self.data = data
                self.metadata = metadata

            def open_download_stream(self, blob_id):
                self.downloaded_blob_id = blob_id
                return SimpleNamespace(read=lambda: self.data)

        bucket = FakeBucket()
        blob = MongoBlobClient(bucket, "images", "sample-image.png")
        blob.upload_blob(
            b"image-bytes",
            overwrite=True,
            content_settings=SimpleNamespace(content_type="image/png"),
        )
        self.assertEqual(blob.url, "/api/media/images/sample-image.png")
        self.assertEqual(blob.download_blob().readall(), b"image-bytes")
        self.assertEqual(bucket.metadata, {"content_type": "image/png"})
        self.assertEqual(bucket.filters, {"_id": "sample-image.png"})
        self.assertEqual(bucket.blob_id, "sample-image.png")
        self.assertEqual(bucket.filename, "sample-image.png")
        self.assertEqual(bucket.downloaded_blob_id, "sample-image.png")

    def test_missing_gridfs_blob_maps_to_storage_not_found(self):
        class MissingBucket:
            def find(self, filters):
                return iter([{"_id": filters["_id"]}])

            def open_download_stream(self, blob_id):
                raise NoFile(f"missing {blob_id}")

        blob = MongoBlobClient(MissingBucket(), "images", "missing.png")
        with self.assertRaises(ResourceNotFoundError):
            blob.download_blob()


class LocalBlobTests(unittest.TestCase):
    def test_filesystem_upload_download_and_path_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            service = LocalBlobService(Path(directory))
            service.create_container("images")
            blob = service.get_blob_client("images", "sample.png")
            blob.upload_blob(b"image-bytes", overwrite=True)
            self.assertEqual(blob.download_blob().readall(), b"image-bytes")
            self.assertEqual(blob.url, "/api/media/images/sample.png")
            with self.assertRaises(ValueError):
                service.get_blob_client("images", "../outside.png")


if __name__ == "__main__":
    unittest.main()
