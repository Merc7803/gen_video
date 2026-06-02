from crawling_agent.config import Settings
from crawling_agent.storage import initialize_database


def main() -> None:
    settings = Settings.from_env()
    initialize_database(settings.database_path)
    print(f"Initialized database at {settings.database_path}")


if __name__ == "__main__":
    main()
