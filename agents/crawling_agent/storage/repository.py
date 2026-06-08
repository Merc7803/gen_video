from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from crawling_agent.domain import ArticleCandidate, CrawlStep, Source, utc_now


def _dt(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class Repository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def upsert_sources(self, sources: list[Source]) -> None:
        now = utc_now().isoformat()
        self.connection.executemany(
            """
            INSERT INTO sources (id, name, type, enabled, url, query, tags_json, language, metadata_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              name=excluded.name,
              type=excluded.type,
              enabled=excluded.enabled,
              url=excluded.url,
              query=excluded.query,
              tags_json=excluded.tags_json,
              language=excluded.language,
              metadata_json=excluded.metadata_json,
              updated_at=excluded.updated_at
            """,
            [
                (
                    source.id,
                    source.name,
                    source.type,
                    int(source.enabled),
                    source.url,
                    source.query,
                    json.dumps(source.tags),
                    source.language,
                    json.dumps(source.metadata),
                    now,
                )
                for source in sources
            ],
        )
        self.connection.commit()

    def create_run(self, run_id: str, total_sources: int) -> None:
        self.connection.execute(
            """
            INSERT INTO crawl_runs (id, started_at, status, total_sources)
            VALUES (?, ?, 'running', ?)
            """,
            (run_id, utc_now().isoformat(), total_sources),
        )
        self.connection.commit()

    def finish_run(self, run_id: str, status: str, total_candidates: int, inserted_count: int, duplicate_count: int, error_count: int) -> None:
        self.connection.execute(
            """
            UPDATE crawl_runs
            SET finished_at=?, status=?, total_candidates=?, inserted_count=?, duplicate_count=?, error_count=?
            WHERE id=?
            """,
            (utc_now().isoformat(), status, total_candidates, inserted_count, duplicate_count, error_count, run_id),
        )
        self.connection.commit()

    def record_step(self, step: CrawlStep) -> None:
        self.connection.execute(
            """
            INSERT INTO crawl_steps (run_id, source_id, step, status, input_count, output_count, duration_ms, message, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                step.run_id,
                step.source_id,
                step.step,
                step.status,
                step.input_count,
                step.output_count,
                step.duration_ms,
                step.message,
                step.error,
                utc_now().isoformat(),
            ),
        )
        self.connection.commit()

    def insert_article(self, article: ArticleCandidate) -> tuple[bool, int | None]:
        try:
            cursor = self.connection.execute(
                """
                INSERT INTO articles (
                  title, url, canonical_url, content_hash, source_id, published_at, discovered_at,
                  summary, content_text, language, tags_json, raw_metadata_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    article.title,
                    article.url,
                    article.canonical_url,
                    article.content_hash,
                    article.source_id,
                    _dt(article.published_at),
                    _dt(article.discovered_at),
                    article.summary,
                    article.content_text,
                    article.language,
                    json.dumps(article.tags),
                    json.dumps(article.raw_metadata),
                    utc_now().isoformat(),
                ),
            )
            self.connection.commit()
            return True, int(cursor.lastrowid)
        except sqlite3.IntegrityError:
            return False, None

    def get_source_cursor(self, source_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM source_cursors WHERE source_id = ?",
            (source_id,),
        ).fetchone()
        return _row_to_dict(row) if row else None

    def update_source_cursor(
        self,
        source_id: str,
        *,
        last_successful_scan_at: datetime,
        last_seen_published_at: datetime | None = None,
        last_seen_item_id: str | None = None,
    ) -> None:
        previous = self.get_source_cursor(source_id)
        seen_at = _dt(last_seen_published_at)
        if seen_at is None and previous:
            seen_at = previous.get("last_seen_published_at")
        item_id = last_seen_item_id
        if item_id is None and previous:
            item_id = previous.get("last_seen_item_id")

        self.connection.execute(
            """
            INSERT INTO source_cursors (
              source_id, last_successful_scan_at, last_seen_published_at,
              last_seen_item_id, updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
              last_successful_scan_at=excluded.last_successful_scan_at,
              last_seen_published_at=excluded.last_seen_published_at,
              last_seen_item_id=excluded.last_seen_item_id,
              updated_at=excluded.updated_at
            """,
            (
                source_id,
                _dt(last_successful_scan_at),
                seen_at,
                item_id,
                utc_now().isoformat(),
            ),
        )
        self.connection.commit()

    def insert_raw_payload(
        self,
        *,
        run_id: str,
        source_id: str,
        payload_type: str,
        url: str,
        object_key: str,
        content_type: str,
        sha256: str,
        byte_size: int,
        storage_backend: str,
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO raw_payloads (
              run_id, source_id, payload_type, url, object_key, content_type,
              sha256, byte_size, storage_backend, fetched_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                source_id,
                payload_type,
                url,
                object_key,
                content_type,
                sha256,
                byte_size,
                storage_backend,
                utc_now().isoformat(),
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def log(self, level: str, logger: str, message: str, *, run_id: str | None = None, source_id: str | None = None, step: str | None = None, event: str | None = None, extra: dict[str, Any] | None = None) -> None:
        self.connection.execute(
            """
            INSERT INTO app_logs (timestamp, level, logger, run_id, source_id, step, event, message, extra_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (utc_now().isoformat(), level, logger, run_id, source_id, step, event, message, json.dumps(extra or {})),
        )
        self.connection.commit()

    def list_articles(
        self,
        limit: int = 50,
        offset: int = 0,
        source_id: str | None = None,
        keyword: str | None = None,
        language: str | None = None,
        tag: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if source_id:
            clauses.append("a.source_id = ?")
            params.append(source_id)
        if keyword:
            clauses.append("(a.title LIKE ? OR a.summary LIKE ?)")
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        if language:
            clauses.append("a.language = ?")
            params.append(language)
        if tag:
            clauses.append("a.tags_json LIKE ?")
            params.append(f"%{tag}%")
        if date_from:
            clauses.append("COALESCE(a.published_at, a.discovered_at) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("COALESCE(a.published_at, a.discovered_at) <= ?")
            params.append(date_to)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.connection.execute(
            f"""
            SELECT a.*, s.name AS source_name
            FROM articles a
            LEFT JOIN sources s ON s.id = a.source_id
            {where}
            ORDER BY COALESCE(a.published_at, a.discovered_at) DESC
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def list_articles_pending_extraction(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT a.*, s.name AS source_name
            FROM articles a
            LEFT JOIN sources s ON s.id = a.source_id
            WHERE a.content_text IS NULL OR TRIM(a.content_text) = ''
            ORDER BY COALESCE(a.published_at, a.discovered_at) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def update_article_extraction(
        self,
        article_id: int,
        *,
        title: str,
        content_text: str,
        summary: str | None,
        language: str | None,
        raw_metadata: dict[str, Any],
    ) -> None:
        self.connection.execute(
            """
            UPDATE articles
            SET title = ?, content_text = ?, summary = ?, language = ?, raw_metadata_json = ?
            WHERE id = ?
            """,
            (title, content_text, summary, language, json.dumps(raw_metadata), article_id),
        )
        self.connection.commit()

    def merge_article_raw_metadata(self, article_id: int, metadata: dict[str, Any]) -> None:
        article = self.get_article(article_id)
        if article is None:
            return
        raw_metadata = dict(article.get("raw_metadata") or {})
        raw_metadata.update(metadata)
        self.connection.execute(
            """
            UPDATE articles
            SET raw_metadata_json = ?
            WHERE id = ?
            """,
            (json.dumps(raw_metadata), article_id),
        )
        self.connection.commit()

    def save_article_relevance_decision(self, article_id: int, decision: dict[str, Any]) -> None:
        self.merge_article_raw_metadata(article_id, {"relevance_decision": decision})

    def get_article(self, article_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            """
            SELECT a.*, s.name AS source_name
            FROM articles a
            LEFT JOIN sources s ON s.id = a.source_id
            WHERE a.id = ?
            """,
            (article_id,),
        ).fetchone()
        return _row_to_dict(row) if row else None

    def list_sources(self) -> list[dict[str, Any]]:
        return [_row_to_dict(row) for row in self.connection.execute("SELECT * FROM sources ORDER BY name").fetchall()]

    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM crawl_runs ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.connection.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        return _row_to_dict(row) if row else None

    def list_run_steps(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM crawl_steps WHERE run_id = ? ORDER BY id",
            (run_id,),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def list_run_logs(self, run_id: str, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM app_logs WHERE run_id = ? ORDER BY id DESC LIMIT ?",
            (run_id, limit),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def list_raw_payloads(self, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id is None:
            rows = self.connection.execute("SELECT * FROM raw_payloads ORDER BY id").fetchall()
        else:
            rows = self.connection.execute(
                "SELECT * FROM raw_payloads WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def insert_llm_run(
        self,
        *,
        run_id: str,
        agent: str,
        item_id: str,
        model: str,
        artifact_path: str,
        validation_ok: bool,
        validation_errors: list[str],
        latency_ms: int | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        cost_estimate_usd: float | None = None,
        created_at: datetime | None = None,
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO llm_runs (
              run_id, agent, item_id, model, artifact_path, validation_ok,
              validation_errors_json, latency_ms, input_tokens, output_tokens,
              total_tokens, cost_estimate_usd, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(artifact_path) DO UPDATE SET
              run_id=excluded.run_id,
              agent=excluded.agent,
              item_id=excluded.item_id,
              model=excluded.model,
              validation_ok=excluded.validation_ok,
              validation_errors_json=excluded.validation_errors_json,
              latency_ms=excluded.latency_ms,
              input_tokens=excluded.input_tokens,
              output_tokens=excluded.output_tokens,
              total_tokens=excluded.total_tokens,
              cost_estimate_usd=excluded.cost_estimate_usd,
              created_at=excluded.created_at
            """,
            (
                run_id,
                agent,
                item_id,
                model,
                artifact_path,
                int(validation_ok),
                json.dumps(validation_errors),
                latency_ms,
                input_tokens,
                output_tokens,
                total_tokens,
                cost_estimate_usd,
                _dt(created_at or utc_now()),
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def get_latest_llm_run(self) -> dict[str, Any] | None:
        row = self.connection.execute(
            """
            SELECT * FROM llm_runs
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ).fetchone()
        return _row_to_dict(row) if row else None

    def delete_llm_runs_older_than(self, cutoff: datetime) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM llm_runs WHERE created_at < ? ORDER BY created_at",
            (_dt(cutoff),),
        ).fetchall()
        removed = [_row_to_dict(row) for row in rows]
        self.connection.execute("DELETE FROM llm_runs WHERE created_at < ?", (_dt(cutoff),))
        self.connection.commit()
        return removed

    def delete_app_logs_older_than(self, cutoff: datetime, *, event: str | None = None) -> int:
        if event:
            cursor = self.connection.execute(
                "DELETE FROM app_logs WHERE timestamp < ? AND event = ?",
                (_dt(cutoff), event),
            )
        else:
            cursor = self.connection.execute("DELETE FROM app_logs WHERE timestamp < ?", (_dt(cutoff),))
        self.connection.commit()
        return int(cursor.rowcount)


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    for key in ("tags_json", "raw_metadata_json", "metadata_json", "extra_json", "validation_errors_json"):
        if key in result and result[key]:
            result[key.removesuffix("_json")] = json.loads(result[key])
    return result
