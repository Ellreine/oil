#!/bin/bash

echo "⏳ Ожидание готовности PostgreSQL..."

while ! python init_db.py; do
  echo "⏳ PostgreSQL еще не готов, ждем 5 секунд..."
  sleep 5
done

echo "✅ PostgreSQL готов, запускаем приложение"
exec uvicorn app:app --host 0.0.0.0 --port 8000
