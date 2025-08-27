# Oil Producer Project

Проект для мониторинга и управления нефтедобывающими установками.

## Архитектура

- **admin** - Административная панель (FastAPI + PostgreSQL)
- **asmotors1** - Первый сервис мониторинга (FastAPI + CSV)
- **asmotors2** - Второй сервис мониторинга (FastAPI + CSV)

## Запуск

### 1. Запуск с PostgreSQL

```bash
# Запуск всех сервисов
docker-compose up -d

# Проверка статуса
docker-compose ps

# Просмотр логов
docker-compose logs -f admin
```

### 2. Доступ к сервисам

- **Admin Panel**: http://localhost:8000 (admin/admin)
- **Asmotors1**: http://localhost:8001
- **Asmotors2**: http://localhost:8002
- **PostgreSQL**: localhost:5432

### 3. База данных

PostgreSQL автоматически создается с параметрами:
- База данных: `oil_admin`
- Пользователь: `postgres`
- Пароль: `postgres`
- Порт: `5432`

## Структура проекта

```
oil/
├── admin/                 # Административная панель
│   ├── app.py           # Основное приложение
│   ├── requirements.txt  # Зависимости Python
│   ├── Dockerfile       # Docker образ
│   └── init_db.py       # Инициализация БД
├── asmotors1/            # Первый сервис мониторинга
├── asmotors2/            # Второй сервис мониторинга
├── Data_Set_main/        # CSV файлы с данными
└── docker-compose.yml    # Конфигурация Docker
```

## Миграция с MySQL на PostgreSQL

Проект переведен с MySQL на PostgreSQL:

1. **Обновлены зависимости**: добавлен `psycopg2-binary`
2. **Изменены модели**: добавлены ограничения длины для строк
3. **Обновлен docker-compose.yml**: добавлен PostgreSQL сервис
4. **Добавлен скрипт инициализации**: `init_db.py`

## Устранение неполадок

### PostgreSQL не запускается

```bash
# Проверка логов PostgreSQL
docker-compose logs postgres

# Перезапуск PostgreSQL
docker-compose restart postgres
```

### Admin не подключается к БД

```bash
# Проверка подключения к PostgreSQL
docker-compose exec admin python init_db.py

# Проверка логов admin
docker-compose logs admin
```

### Очистка данных

```bash
# Остановка всех сервисов
docker-compose down

# Удаление данных PostgreSQL
docker-compose down -v

# Перезапуск
docker-compose up -d
```
