#!/usr/bin/env python3
"""
Простой скрипт для инициализации PostgreSQL базы данных
"""
import os
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

def init_database():
    """Инициализирует базу данных PostgreSQL"""
    # Получаем параметры подключения из переменных окружения
    db_host = os.getenv("POSTGRES_HOST", "postgres")
    db_port = os.getenv("POSTGRES_PORT", "5432")
    db_name = os.getenv("POSTGRES_DB", "oil_admin")
    db_user = os.getenv("POSTGRES_USER", "postgres")
    db_password = os.getenv("POSTGRES_PASSWORD", "postgres")
    
    # Формируем URL подключения
    database_url = f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
    
    print(f"🔌 Подключение к PostgreSQL: {db_host}:{db_port}/{db_name}")
    
    try:
        # Создаем подключение к PostgreSQL
        engine = create_engine(database_url)
        
        # Проверяем подключение
        with engine.connect() as conn:
            result = conn.execute(text("SELECT version()"))
            version = result.fetchone()[0]
            print(f"✅ Подключение к PostgreSQL успешно")
            print(f"📊 Версия: {version}")
            
            # Проверяем существование базы данных
            result = conn.execute(text("SELECT current_database()"))
            current_db = result.fetchone()[0]
            print(f"🗄️ Текущая база данных: {current_db}")
            
        print("✅ База данных PostgreSQL готова к работе")
        return True
        
    except OperationalError as e:
        print(f"❌ Ошибка подключения к PostgreSQL: {e}")
        print("💡 Убедитесь, что:")
        print("   - PostgreSQL сервер запущен")
        print("   - Параметры подключения корректны")
        print("   - База данных создана")
        return False
    except Exception as e:
        print(f"❌ Неожиданная ошибка: {e}")
        return False

if __name__ == "__main__":
    print("🚀 Инициализация PostgreSQL базы данных...")
    
    if init_database():
        print("✅ Инициализация завершена успешно")
        sys.exit(0)
    else:
        print("❌ Инициализация завершена с ошибками")
        sys.exit(1)
