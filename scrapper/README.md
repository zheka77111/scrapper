# Проект по сбору и обработке новостей

Этот проект представляет собой систему для сбора, обработки и хранения новостных статей из различных источников. Он использует комбинацию библиотек для веб-скрапинга и большую языковую модель для анализа контента.

## Основные технологии

*   **Python:** Основной язык проекта.
*   **Firecrawl & Trafilatura:** Используются для веб-скрапинга и извлечения контента.
*   **Langchain & GigaChat:** Применяются для продвинутой обработки текста, такой как извлечение дат, тегирование контента и поиск ссылок на новости.
*   **SQLAlchemy & asyncpg:** Обеспечивают асинхронное взаимодействие с базой данных PostgreSQL.
*   **Docker:** Используется для контейнеризации приложения и его базы данных.
*   **Pydantic:** Используется для валидации данных и управления настройками.

## Архитектура

1.  **Конфигурация:** Приложение считывает файл `source_config.yaml` для получения списка источников новостей для скрапинга.
2.  **Краулинг:** Для каждого источника используется `firecrawl` для получения URL-адресов.
3.  **Фильтрация:** Полученные URL-адреса фильтруются для исключения уже обработанных ссылок и соответствия определенным шаблонам, указанным в конфигурации.
4.  **Извлечение контента:** `trafilatura` используется для извлечения основного контента из URL-адресов статей.
5.  **Обработка данных:** Извлеченный контент обрабатывается с помощью языковой модели GigaChat для извлечения метаданных, таких как даты публикации и теги.
6.  **Хранение:** Обработанные данные затем сохраняются в базе данных PostgreSQL с использованием SQLAlchemy.

## Конфигурация фильтрации ссылок (`source_config.yaml`)

Файл `source_config.yaml` является центральным для управления источниками данных и правилами отбора ссылок.

### Структура источника

Каждый источник (например, `openai`, `huggingface`) настраивается со следующими параметрами:

-   `name`: Уникальное имя источника.
-   `host`: Доменное имя сайта. Используется для отбора ссылок, принадлежащих только этому домену.
-   `directory_urls`: Стартовые URL для начала обхода сайта.
-   `config`: **Ключевой блок для фильтрации**, содержащий правила отбора.

### Параметры фильтрации в `config`

Блок `config` определяет, какие ссылки будут обработаны, а какие — проигнорированы. Рассмотрим на примере:

```yaml
openai:
  name: openai
  host: openai.com
  directory_urls:
  - https://openai.com/ru-RU/news/
  config:
    stop_urls:
    - https://openai.com/ru-RU/news/research/
    excluded:
    - product-releases
    - '#'
    - jobs
    - legal
    included:
    - research
    - index
    - news
    patterns: []
```

-   `stop_urls`: Список **точных** URL-адресов для игнорирования.
-   `excluded`: Список **подстрок**. Если URL содержит любую из них, он будет отброшен (например, ссылки на разделы `jobs`, `legal`).
-   `included`: Список **подстрок**. URL **должен содержать хотя бы одну** из этих подстрок, чтобы пройти дальше (например, `research` или `news`).
-   `positive_patterns` / `negative_patterns`: (Опционально) Позволяют задать **регулярные выражения** для более сложной и точной фильтрации.

### Логика работы фильтра

Функция `filter_crawled_job` (из `utils.py`) применяет эти правила в следующем порядке:

1.  **Отбор по хосту**: Оставляет только ссылки, соответствующие `host`.
2.  **Проверка по `stop_urls`**: Удаляет полные совпадения.
3.  **Проверка по `included`**: Оставляет ссылки, содержащие хотя бы одну из подстрок.
4.  **Проверка по `excluded`**: Удаляет ссылки, содержащие любую из запрещенных подстрок.
5.  **Удаление дубликатов**: В конце из итогового списка убираются все дубли.

Эта система позволяет гибко настраивать сборщик на извлечение только релевантного контента с каждого сайта.

## Запуск проекта

### 1. Установка зависимостей

Проект использует `uv` для управления зависимостями. Для установки зависимостей выполните:

```bash
uv sync
```

### 2. Настройка переменных окружения

Создайте файл `.env` в корне проекта и добавьте следующие переменные:

```
GIGACHAT_API_KEY=ваш_api_ключ_gigachat
DATABASE_URL=postgresql+asyncpg://user:password@host:port/dbname
```

### 3. Запуск PostgreSQL и Firecrawl

Для работы проекта необходим развернутый сервис Firecrawl. Укажите ссылку на ваш развернутый Firecrawl, `api_key` и `api_url` в файле [source_config.yaml](source_config.yaml).

```yaml
firecrawl:
  api: "ВАШ_URL_FIRECRWAL_API"
  api-key: "ВАШ_API_КЛЮЧ_FIRECRWAL"
```

Вы можете запустить сервисы PostgreSQL и другие компоненты, используя `docker-compose.yml`:

```bash
docker-compose up -d
```
После этого создайте таблицу для сбора новостей;

CREATE TABLE extracted_data (
    id SERIAL PRIMARY KEY,
    url VARCHAR(2048) NOT NULL,
    title TEXT,
    description TEXT,
    author VARCHAR(255),
    published_date TIMESTAMP WITH TIME ZONE,
    content TEXT,
    extracted_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    confidence FLOAT,
    extraction_method VARCHAR(50),
    category JSONB,
    tags JSONB,
    extraction_time_ms FLOAT,
    q_metric INT
);

### 4. Запуск приложения

Основная логика приложения находится в [app.py](app.py). Для запуска скрапера выполните:

```bash
uv run app.py
```
### 5. Запуск по расписанию через cron

Соберите [Dockerfile](Dockerfile) через `docker build . -t scraper`. Далее поднимите [docker-compose.yaml](docker-compose.yaml) командой `docker-compose up`.
Строка ниже в `Dockerfile` настраивает период запуска краулера. Например: 26 14 * * * - запуск каждый день в 14:26.
RUN echo "26 14 * * * cd /app && /app/.venv/bin/python app.py > /proc/1/fd/1 2>/proc/1/fd/2" | crontab -

## API Endpoints

The `api.py` file provides the following endpoints to access the collected news data:

### Get Last News

-   **Endpoint:** `/news/last`
-   **Method:** `GET`
-   **Description:** Fetches the most recent news articles from the last 24 hours.
-   **Parameters:**
    -   `limit` (optional): Limits the number of news articles returned. Defaults to `100`.

**Example:**

```bash
curl "http://localhost:8000/news/last?limit=10"
```

### Get News From Date Range

-   **Endpoint:** `/news/from_date`
-   **Method:** `GET`
-   **Description:** Fetches news articles within a specified date range.
-   **Parameters:**
    -   `news_from`: The start date in `dd.mm.yyyy` format.
    -   `news_to`: The end date in `dd.mm.yyyy` format.
    -   `limit` (optional): Limits the number of news articles returned. Defaults to `100`.

**Example:**

```bash
curl "http://localhost:8000/news/from_date?news_from=01.01.2024&news_to=31.01.2024&limit=50"
```

Не забудьте сделать права на чтение и запись для папки postgres_data через chmod. (sudo chown dnsmasq:root postgres_data/ - это если надо постась владельца.)