"""Catálogo de trechos selecionados, isolado do índice de boletins aprovados."""

import hashlib
import json
import os

import requests

from .policies import digest, normalize

INDEX = "prompta-trechos-v1"
PASSAGE_SIZE = 3000
BATCH_SIZE = 100


class ExcerptCatalog:
    def __init__(self):
        self.url = os.getenv("PRODUCT_OPENSEARCH_URL", "http://opensearch:9200").rstrip(
            "/"
        )
        self.http = requests.Session()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.http.close()

    def prepare(self):
        url = f"{self.url}/{INDEX}"
        response = self.http.head(url, timeout=10)
        if response.status_code != 404:
            response.raise_for_status()
            return
        fields = {
            k: {"type": "keyword"}
            for k in (
                "run",
                "journal",
                "mode",
                "policy",
                "parser_version",
                "publication",
                "artifact",
                "sha256",
                "rules",
                "matched_terms",
                "url",
                "reference",
                "category",
            )
        }
        fields.update(
            edition={"type": "date", "format": "strict_date"},
            policy_version={"type": "integer"},
            text={"type": "text", "analyzer": "portuguese"},
            title={"type": "text"},
            page={"type": "integer"},
            offset={"type": "integer"},
        )
        response = self.http.put(
            url,
            json={
                "settings": {"number_of_shards": 1, "number_of_replicas": 0},
                "mappings": {"dynamic": "strict", "properties": fields},
            },
            timeout=30,
        )
        if (
            response.status_code == 400
            and response.json().get("error", {}).get("type")
            == "resource_already_exists_exception"
        ):
            return
        response.raise_for_status()

    def write(self, row, candidates):
        terms = {rule["id"]: rule["term"] for rule in row.get("rules", [])}
        refs = {}
        lines = []

        def flush():
            response = self.http.post(
                f"{self.url}/_bulk",
                data=("\n".join(lines) + "\n").encode(),
                headers={"Content-Type": "application/x-ndjson"},
                timeout=45,
            )
            response.raise_for_status()
            if response.json()["errors"]:
                raise RuntimeError("OpenSearch não confirmou todos os trechos.")
            lines.clear()

        for act in candidates:
            parts = refs[act["id"]] = []
            rules = act.get("selection", {}).get("matches", [])
            selected_terms = {
                terms[key]: " " + normalize(terms[key]) + " "
                for key in rules
                if key in terms
            }
            for offset in range(0, len(act["text"]), PASSAGE_SIZE):
                text = act["text"][offset : offset + PASSAGE_SIZE]
                normalized = " " + normalize(text) + " "
                sha = hashlib.sha256(text.encode()).hexdigest()
                doc = dict(
                    run=str(row["id"]),
                    journal=row["journal"],
                    edition=row["edition"].isoformat(),
                    mode=row["mode"],
                    policy=row["policy_hash"],
                    policy_version=row["version"],
                    parser_version=row["manifest"].get("parser_version"),
                    publication=act["id"],
                    artifact=act["artifact"],
                    page=act.get("page"),
                    url=act["url"],
                    reference=act.get("reference"),
                    title=act["title"],
                    offset=offset,
                    category=act.get("category"),
                    rules=rules,
                    matched_terms=[
                        term
                        for term, pattern in selected_terms.items()
                        if pattern in normalized
                    ],
                    text=text,
                    sha256=sha,
                )
                key = digest(doc)
                parts.append({"id": key, "sha256": sha, "offset": offset})
                lines.extend(
                    [
                        json.dumps({"index": {"_index": INDEX, "_id": key}}),
                        json.dumps(doc, ensure_ascii=False, allow_nan=False),
                    ]
                )
                if len(lines) == 2 * BATCH_SIZE:
                    flush()
        if lines:
            flush()
        return refs

    def read_selected(self, candidates, refs):
        keys = [ref["id"] for act in candidates for ref in refs[act["id"]]]
        texts = {}
        for offset in range(0, len(keys), BATCH_SIZE):
            batch = keys[offset : offset + BATCH_SIZE]
            result = self.http.post(
                f"{self.url}/{INDEX}/_mget", json={"ids": batch}, timeout=30
            )
            result.raise_for_status()
            for key, hit in zip(batch, result.json()["docs"], strict=True):
                if (
                    not hit.get("found")
                    or hit["_id"] != key
                    or digest(hit["_source"]) != key
                ):
                    raise ValueError("Trecho ausente ou divergente no catálogo.")
                texts[key] = hit["_source"]["text"]
        return [
            {
                **act,
                "text": "".join(texts[r["id"]] for r in refs[act["id"]]),
                "catalog_refs": refs[act["id"]],
            }
            for act in candidates
        ]
