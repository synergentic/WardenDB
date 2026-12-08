"""MongoDB database adapter."""

from __future__ import annotations

import time
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, serialize_value
from wardendb.models import QueryResult


class MongoDBAdapter(DatabaseAdapter):
    """Adapter for MongoDB via pymongo."""

    def _client(self):
        from pymongo import MongoClient

        uri = self.secret.uri or self.config.uri
        if uri:
            return MongoClient(uri, serverSelectionTimeoutMS=5000)

        kwargs: dict[str, Any] = {
            "host": self.config.host or "localhost",
            "port": self.config.port or 27017,
            "serverSelectionTimeoutMS": 5000,
        }
        if self.config.username:
            kwargs["username"] = self.config.username
        if self.secret.password:
            kwargs["password"] = self.secret.password
        return MongoClient(**kwargs)

    def test_connection(self) -> tuple[bool, str]:
        try:
            with self._client() as client:
                info = client.server_info()
            return True, f"MongoDB connected: version {info.get('version', 'ok')}"
        except Exception as exc:
            return False, f"MongoDB connection failed: {exc}"

    def list_databases(self) -> list[str]:
        with self._client() as client:
            return sorted(client.list_database_names())

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        with self._client() as client:
            db = client[database]
            names = sorted(db.list_collection_names())
            return [{"schema": database, "name": name, "type": "collection"} for name in names]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        with self._client() as client:
            coll = client[database][table]
            samples = list(coll.find({}, limit=20))
            field_types: dict[str, set[str]] = {}
            for doc in samples:
                for k, v in doc.items():
                    field_types.setdefault(str(k), set()).add(type(v).__name__)
            return [
                {"column": field, "type": " | ".join(sorted(types)), "nullable": True}
                for field, types in field_types.items()
            ]

    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        raise NotImplementedError(
            "Use execute_mongodb_operation for MongoDB connections instead of SQL execute_query."
        )

    def execute_mongodb_operation(
        self,
        database: str,
        collection: str | None,
        operation: str,
        payload: dict[str, Any] | None = None,
        max_rows: int = 200,
    ) -> QueryResult:
        start = time.perf_counter()
        args = payload or {}
        op = operation.strip().lower()

        with self._client() as client:
            db = client[database]

            if op == "list_collections":
                names = sorted(db.list_collection_names())
                docs = [{"collection": n} for n in names]
                return self._doc_result(docs, start)

            if op == "command":
                cmd = args.get("command") or args
                res = db.command(cmd)
                return self._doc_result([serialize_value(res)], start)

            if not collection:
                raise ValueError(
                    f"Collection name is required for MongoDB operation '{operation}'."
                )

            coll = db[collection]

            if op == "find":
                flt = args.get("filter", {})
                proj = args.get("projection")
                sort = args.get("sort")
                limit = min(int(args.get("limit", max_rows)), max_rows)
                cursor = coll.find(flt, proj)
                if sort:
                    cursor = cursor.sort(sort)
                fetched = list(cursor.limit(limit + 1))
                truncated = len(fetched) > limit
                docs = [serialize_value(d) for d in fetched[:limit]]
                return self._doc_result(docs, start, truncated=truncated)

            if op == "aggregate":
                pipeline = list(args.get("pipeline", []))
                fetched = list(coll.aggregate(pipeline))
                truncated = len(fetched) > max_rows
                docs = [serialize_value(d) for d in fetched[:max_rows]]
                return self._doc_result(docs, start, truncated=truncated)

            if op in ("count", "count_documents"):
                cnt = coll.count_documents(args.get("filter", {}))
                return self._doc_result([{"count": cnt}], start)

            if op == "distinct":
                field = args["field"]
                vals = coll.distinct(field, args.get("filter", {}))
                docs = [{"values": [serialize_value(v) for v in vals[:max_rows]]}]
                return self._doc_result(docs, start, truncated=len(vals) > max_rows)

            if op == "insert_one":
                res = coll.insert_one(args["document"])
                return self._write_result(1, start, f"Inserted _id={res.inserted_id}")

            if op == "insert_many":
                res = coll.insert_many(args["documents"])
                return self._write_result(
                    len(res.inserted_ids), start, f"Inserted {len(res.inserted_ids)} documents."
                )

            if op == "update_one":
                res = coll.update_one(
                    args.get("filter", {}), args["update"], upsert=bool(args.get("upsert", False))
                )
                return self._write_result(
                    res.modified_count,
                    start,
                    f"Matched {res.matched_count}, modified {res.modified_count}.",
                )

            if op == "update_many":
                res = coll.update_many(
                    args.get("filter", {}), args["update"], upsert=bool(args.get("upsert", False))
                )
                return self._write_result(
                    res.modified_count,
                    start,
                    f"Matched {res.matched_count}, modified {res.modified_count}.",
                )

            if op == "replace_one":
                res = coll.replace_one(
                    args.get("filter", {}),
                    args["replacement"],
                    upsert=bool(args.get("upsert", False)),
                )
                return self._write_result(
                    res.modified_count,
                    start,
                    f"Matched {res.matched_count}, modified {res.modified_count}.",
                )

            if op == "delete_one":
                res = coll.delete_one(args.get("filter", {}))
                return self._write_result(res.deleted_count, start, f"Deleted {res.deleted_count}.")

            if op == "delete_many":
                res = coll.delete_many(args.get("filter", {}))
                return self._write_result(res.deleted_count, start, f"Deleted {res.deleted_count}.")

            if op == "create_collection":
                db.create_collection(collection)
                return self._write_result(0, start, f"Created collection '{collection}'.")

            if op == "drop_collection":
                db.drop_collection(collection)
                return self._write_result(0, start, f"Dropped collection '{collection}'.")

            if op == "create_index":
                keys = args["keys"]
                name = coll.create_index(keys)
                return self._write_result(0, start, f"Created index '{name}'.")

            if op == "drop_index":
                index_name = args["index_name"]
                coll.drop_index(index_name)
                return self._write_result(0, start, f"Dropped index '{index_name}'.")

            raise ValueError(f"Unsupported MongoDB operation '{operation}'.")

    @staticmethod
    def _doc_result(
        docs: list[dict[str, Any]], start: float, truncated: bool = False
    ) -> QueryResult:
        elapsed = (time.perf_counter() - start) * 1000.0
        return QueryResult(
            documents=docs,
            row_count=len(docs),
            truncated=truncated,
            execution_ms=round(elapsed, 2),
        )

    @staticmethod
    def _write_result(affected: int, start: float, message: str) -> QueryResult:
        elapsed = (time.perf_counter() - start) * 1000.0
        return QueryResult(
            affected_rows=affected,
            execution_ms=round(elapsed, 2),
            message=message,
        )
