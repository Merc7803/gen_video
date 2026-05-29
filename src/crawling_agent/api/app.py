from __future__ import annotations

from pathlib import Path
from typing import Annotated, Iterator

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from crawling_agent.config import Settings, load_sources
from crawling_agent.observability import configure_logging
from crawling_agent.storage import Repository, connect, initialize_database
from crawling_agent.worker import CrawlRunner


def get_settings() -> Settings:
    return Settings.from_env()


def get_repository(settings: Annotated[Settings, Depends(get_settings)]) -> Iterator[Repository]:
    initialize_database(settings.database_path)
    with connect(settings.database_path) as connection:
        yield Repository(connection)


def create_app() -> FastAPI:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    initialize_database(settings.database_path)
    _sync_configured_sources(settings)

    app = FastAPI(title="Crawling Agent", version="0.1.0")
    base_dir = Path(__file__).resolve().parents[1]
    templates = Jinja2Templates(directory=str(base_dir / "web" / "templates"))
    app.mount("/static", StaticFiles(directory=str(base_dir / "web" / "static")), name="static")

    @app.get("/api/articles")
    def list_articles(
        repository: Annotated[Repository, Depends(get_repository)],
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        source_id: str | None = None,
        keyword: str | None = None,
        language: str | None = None,
        tag: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, object]:
        return {
            "items": repository.list_articles(limit, offset, source_id, keyword, language, tag, date_from, date_to),
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/articles/{article_id}")
    def get_article(article_id: int, repository: Annotated[Repository, Depends(get_repository)]) -> dict[str, object]:
        article = repository.get_article(article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        return article

    @app.get("/api/sources")
    def list_sources(repository: Annotated[Repository, Depends(get_repository)]) -> dict[str, object]:
        return {"items": repository.list_sources()}

    @app.get("/api/runs")
    def list_runs(
        repository: Annotated[Repository, Depends(get_repository)],
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> dict[str, object]:
        return {"items": repository.list_runs(limit, offset), "limit": limit, "offset": offset}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str, repository: Annotated[Repository, Depends(get_repository)]) -> dict[str, object]:
        run = repository.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return {"run": run, "steps": repository.list_run_steps(run_id), "logs": repository.list_run_logs(run_id)}

    @app.post("/api/crawl/trigger")
    def trigger_crawl(background_tasks: BackgroundTasks, settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
        background_tasks.add_task(CrawlRunner(settings).run_once)
        return {"status": "scheduled"}

    @app.get("/", response_class=HTMLResponse)
    def articles_page(
        request: Request,
        repository: Annotated[Repository, Depends(get_repository)],
        keyword: str | None = None,
        source_id: str | None = None,
        language: str | None = None,
        tag: str | None = None,
    ) -> HTMLResponse:
        articles = repository.list_articles(limit=50, source_id=source_id, keyword=keyword, language=language, tag=tag)
        return templates.TemplateResponse(
            request,
            "articles.html",
            {
                "request": request,
                "articles": articles,
                "sources": repository.list_sources(),
                "keyword": keyword or "",
                "source_id": source_id or "",
                "language": language or "",
                "tag": tag or "",
            },
        )

    @app.get("/articles/{article_id}", response_class=HTMLResponse)
    def article_page(request: Request, article_id: int, repository: Annotated[Repository, Depends(get_repository)]) -> HTMLResponse:
        article = repository.get_article(article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        return templates.TemplateResponse(request, "article_detail.html", {"request": request, "article": article})

    @app.get("/sources", response_class=HTMLResponse)
    def sources_page(request: Request, repository: Annotated[Repository, Depends(get_repository)]) -> HTMLResponse:
        return templates.TemplateResponse(request, "sources.html", {"request": request, "sources": repository.list_sources()})

    @app.get("/runs", response_class=HTMLResponse)
    def runs_page(request: Request, repository: Annotated[Repository, Depends(get_repository)]) -> HTMLResponse:
        return templates.TemplateResponse(request, "runs.html", {"request": request, "runs": repository.list_runs()})

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_detail_page(request: Request, run_id: str, repository: Annotated[Repository, Depends(get_repository)]) -> HTMLResponse:
        run = repository.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return templates.TemplateResponse(
            request,
            "run_detail.html",
            {"request": request, "run": run, "steps": repository.list_run_steps(run_id), "logs": repository.list_run_logs(run_id)},
        )

    return app


def _sync_configured_sources(settings: Settings) -> None:
    try:
        sources = load_sources(settings.sources_path)
    except FileNotFoundError:
        return
    with connect(settings.database_path) as connection:
        Repository(connection).upsert_sources(sources)


app = create_app()
