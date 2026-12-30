from unittest.mock import MagicMock

from src.services.postgres_search import PostgresSearch, use_postgres


def test_render_compose_host(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    assert use_postgres("auto", "http://opensearch:9200")
    assert not use_postgres("auto", "https://search.example.org")
    assert not use_postgres("opensearch", "http://opensearch:9200")
    monkeypatch.delenv("RENDER")
    assert not use_postgres("auto", "http://opensearch:9200")
    assert use_postgres("postgres", "http://localhost:9200")


def test_parameterized_search():
    database = MagicMock()
    session = database.get_session.return_value.__enter__.return_value
    session.execute.return_value.mappings.return_value = [
        dict(total=2, authors=["A", "B"], abstract="Paper", arxiv_id="123", title="Title")
    ]
    query = "author's search"
    result = PostgresSearch(database).search_unified(query, size=999, categories=["cs.AI"])
    sql, params = session.execute.call_args.args
    assert query not in str(sql)
    assert params["query"] == query and params["size"] == 100
    assert result["total"] == 2
    assert result["hits"][0]["authors"] == "A, B"
    assert result["hits"][0]["chunk_text"] == "Paper"
