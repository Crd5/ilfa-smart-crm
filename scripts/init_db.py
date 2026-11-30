from src.db.connection import create_schema, get_engine


def main() -> None:
    create_schema(get_engine())
    print("Схема PostgreSQL готова.")


if __name__ == "__main__":
    main()
