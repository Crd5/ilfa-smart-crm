"""Import a folder of XLS visit cards: python -m scripts.import_xls <folder>."""

import sys
from pathlib import Path

from sqlalchemy.orm import Session

from src.db.connection import create_schema, get_engine
from src.importer import import_folder


def main() -> None:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Укажите папку с XLS-карточками: python -m scripts.import_xls <папка>")
    engine = get_engine()
    create_schema(engine)
    with Session(engine, expire_on_commit=False) as session, session.begin():
        run = import_folder(Path(sys.argv[1]), session)
    print(f"Файлов: {run.files_total}. Новых визитов: {run.imported}. "
          f"Повторов: {run.duplicates}. Ошибок: {run.errors}.")


if __name__ == "__main__":
    main()
