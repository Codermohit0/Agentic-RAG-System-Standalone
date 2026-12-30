"""Read-only search over the papers already stored by the ingestion pipeline."""

import os
from urllib.parse import urlsplit

from sqlalchemy import text


def use_postgres(mode, host):
    if mode != "auto":
        return mode == "postgres"
    return os.getenv("RENDER") == "true" and urlsplit(host).hostname in {"opensearch", "localhost", "127.0.0.1"}


SEARCH = text("""
    WITH documents AS (
        SELECT arxiv_id, title, abstract, authors, published_date, pdf_url,
               setweight(to_tsvector('english', title), 'A') ||
               setweight(to_tsvector('english', abstract), 'B') ||
               setweight(to_tsvector('english', CAST(authors AS text)), 'C') AS terms,
               websearch_to_tsquery('english', :query) AS q
        FROM papers
        WHERE :all_categories OR jsonb_exists_any(CAST(categories AS jsonb), CAST(:categories AS text[]))
    ), ranked AS (
        SELECT arxiv_id, title, abstract, authors, published_date, pdf_url,
               CASE WHEN arxiv_id = :query THEN 1.0 ELSE ts_rank(terms, q) END AS score
        FROM documents WHERE terms @@ q OR arxiv_id = :query
    )
    SELECT *, count(*) OVER () AS total FROM ranked WHERE score >= :min_score
    ORDER BY CASE WHEN :latest THEN published_date END DESC, score DESC, arxiv_id
    LIMIT :size OFFSET :offset
""")


class PostgresSearch:
    backend = "postgres_fts"
    supports_vectors = False

    def __init__(self, database):
        self.database = database

    def health_check(self):
        with self.database.get_session() as session:
            session.execute(text("SELECT to_tsvector('english', title) FROM papers LIMIT 1"))
        return True

    def get_index_stats(self):
        with self.database.get_session() as session:
            count = session.execute(text("SELECT count(*) FROM papers")).scalar_one()
        return {"index_name": "papers", "document_count": count, "exists": True, "backend": self.backend}

    def search_unified(self, query, query_embedding=None, size=10, from_=0, categories=None,
                       latest=False, use_hybrid=True, min_score=0.0):
        params = dict(query=query.strip()[:500], size=max(1, min(size, 100)), offset=max(0, from_),
                      categories=categories or [], all_categories=not categories,
                      latest=latest, min_score=min_score)
        hits = []
        total = 0
        with self.database.get_session() as session:
            for row in session.execute(SEARCH, params).mappings():
                hit = dict(row)
                total = hit.pop("total")
                if isinstance(hit["authors"], list):
                    hit["authors"] = ", ".join(map(str, hit["authors"]))
                if hit.get("published_date"):
                    hit["published_date"] = hit["published_date"].isoformat()
                hit.update(chunk_text=hit["abstract"], text=hit["abstract"],
                           chunk_id=hit["arxiv_id"] + ":abstract", section_name="Abstract")
                hits.append(hit)
        return {"total": total, "hits": hits, "search_mode": self.backend}
