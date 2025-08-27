FROM python:3.11-slim

WORKDIR /app

# Установка зависимостей
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копирование кода приложения
COPY . .

# Создание директории для базы данных
RUN mkdir -p /app/data

# Делаем скрипт исполняемым
RUN chmod +x /app/start.sh

# Открытие порта
EXPOSE 8000

# Запуск приложения через скрипт ожидания
CMD ["/app/start.sh"]
