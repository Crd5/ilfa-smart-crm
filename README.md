# Ilfa Smart CRM

Каркас бэкенда для работы с визитами, пациентами и услугами клиники. PostgreSQL хранит данные, а модули аналитики и интерфейса могут читать их через SQLAlchemy.

## Локальный запуск

Понадобятся Python 3.13 и Docker с командой `docker compose`. Из корня проекта выполните:

```bash
test -f .env || cp .env.example .env
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait db
python -m scripts.init_db
python -m scripts.seed_demo
```

В `.env.example` указаны параметры локальной базы. Если порт 5432 занят, задайте другой `POSTGRES_PORT` в `.env` до запуска Compose.

Команда `init_db` создаёт таблицы через `Base.metadata.create_all()`. `seed_demo` добавляет 12 синтетических визитов шести пациентов. При повторном запуске команда выведет `Добавлено синтетических визитов: 0.` Для расчёта исторических сегментов на этих данных используйте `as_of = 2026-11-18`.

Чтобы проверить схему, связи и повторную загрузку, выполните `python -m unittest discover -s tests -v` при запущенной локальной PostgreSQL. Тесты работают во временных схемах и откатывают свои изменения.

## Схема для команды

Модели находятся в `src.db.models`. Сессию можно открыть через `Session(get_engine())`, где `get_engine` находится в `src.db.connection`.

| Таблица | Поля и связи |
| --- | --- |
| `patients` | `id`, уникальное `full_name` |
| `doctors` | `id`, уникальное `full_name` |
| `services` | `id`, уникальное `name` |
| `visits` | `id`, `patient_id`, необязательное `doctor_id`, `visit_date`, `total_amount`, уникальное `source_file_hash` в формате SHA-256 |
| `visit_services` | `id`, `visit_id`, `service_id`, целое положительное `quantity`, `unit_price`, `line_amount` |

Денежные поля хранятся как `NUMERIC(14, 2)` и читаются в Python как `Decimal`. Для общих показателей выручки используйте `visits.total_amount`, для показателей по услугам — `visit_services.line_amount`.

Храните исходные карточки, выгрузки и локальные секреты вне истории Git.

## Аналитика и рекомендации

Три функции принимают сессию SQLAlchemy и календарные даты типа datetime.date. Следующий пример работает на синтетических данных из seed_demo.

```python
from datetime import date

from sqlalchemy.orm import Session

from src.analytics import get_dashboard, get_segments
from src.db.connection import get_engine
from src.recommendations import get_recommendations

as_of = date(2026, 11, 18)
with Session(get_engine()) as session:
    dashboard = get_dashboard(date(2025, 1, 1), as_of, session=session)
    segments = get_segments(as_of, session=session)
    recommendations = get_recommendations(as_of, session=session)
```

Дашборд возвращает KPI, динамику, сезонный профиль и топ услуг. Общая выручка, исторический LTV и расходы пациента берутся из `visits.total_amount`, топ услуг — из `visit_services.line_amount`. Средний чек делит выручку в периоде на число визитов со строками услуг. Отдельно доступна выручка на все карточки.

Сегментация возвращает основной сегмент и отдельные признаки: число визитов, давность, расходы, регулярность, высокие расходы, разовость и неактивность. Дата `as_of` включается в расчёт.

По умолчанию рекомендации формируют приглашения для давно не посещавших клинику. Чтобы включить правила по услугам, передайте `service_rules` со связями ID услуги и `ServiceRule`. Неоднозначные этапы направляются сотруднику с пустым полем сообщения пациенту.

При параллельном импорте выполняйте расчёты в транзакции PostgreSQL с уровнем `REPEATABLE READ`. Тогда запросы одного расчёта увидят один снимок данных.

### Повторная сверка архива

```bash
python -m scripts.verify_analytics_archive --archive /path/to/anonymized.rar
```

Для RAR нужен `tar` с поддержкой формата. Для распакованного архива укажите `--xls-dir /path/to/cards`. Сверка сравнивает прямой расчёт по XLS с модулем на SQLite в памяти и выводит агрегаты. Результаты для защиты собраны в [отчёте](docs/analytics-results.md).

## Работа с кодом

Состояние бэкенда, контракты данных и проверки для будущих агентов описаны в [AGENTS.md](AGENTS.md).
