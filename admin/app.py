from fastapi import FastAPI, HTTPException, Depends, Request, status
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta
import os
import secrets
import asyncio
import json
import websockets
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
import hashlib
import contextlib

app = FastAPI(title="Admin Viewer", version="0.5.0")

# PostgreSQL подключение
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/oil_admin")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Модель базы данных
class Connection(Base):
    __tablename__ = "connections"
    id = Column(Integer, primary_key=True, index=True)
    url = Column(String(500), unique=True, index=True)
    name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class User(Base):
    __tablename__ = "admin_users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, index=True)
    password_hash = Column(String(255))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Session(Base):
    __tablename__ = "admin_sessions"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(255), unique=True, index=True)
    user_id = Column(Integer)
    expires_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)

class WebSocketData(Base):
    __tablename__ = "websocket_data"
    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, index=True)
    server_url = Column(String(500), index=True)
    received_at = Column(DateTime, default=datetime.utcnow)
    data = Column(String(10000))

class WebSocketKey(Base):
    __tablename__ = "websocket_keys"
    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, unique=True, index=True)
    access_key = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)

# Создаем таблицы (если не существуют)
try:
    Base.metadata.create_all(bind=engine)
    print("✅ Таблицы PostgreSQL созданы/проверены")
except Exception as e:
    print(f"❌ Ошибка создания таблиц PostgreSQL: {e}")
    print("Убедитесь, что PostgreSQL запущен и доступен")

# Pydantic модели для API
class ConnectionCreate(BaseModel):
    url: str
    name: Optional[str] = None

class ConnectionResponse(BaseModel):
    id: int
    url: str
    name: Optional[str] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True

class LoginRequest(BaseModel):
    username: str
    password: str

class WebSocketDataCreate(BaseModel):
    connection_id: int
    server_url: str
    data: str

class WebSocketDataResponse(BaseModel):
    id: int
    connection_id: int
    server_url: str
    received_at: datetime
    data: str

    class Config:
        from_attributes = True

class WebSocketKeyCreate(BaseModel):
    connection_id: int
    access_key: str

class WebSocketKeyResponse(BaseModel):
    id: int
    connection_id: int
    created_at: datetime

    class Config:
        from_attributes = True

# Менеджер фоновых WebSocket подключений
class WebSocketManager:
    def __init__(self):
        self.active_connections: Dict[int, asyncio.Task] = {}
        self.db = SessionLocal()
        self.last_received_at: Dict[int, datetime] = {}
        self.last_error: Dict[int, str] = {}
    
    async def start_connection(self, connection_id: int, url: str, access_key: str):
        """Запускает фоновое подключение к WebSocket серверу"""
        await self.stop_connection(connection_id)
        
        print(f"🚀 Запуск WebSocket клиента для подключения {connection_id} к {url}")
        task = asyncio.create_task(self._websocket_client(connection_id, url, access_key))
        self.active_connections[connection_id] = task
        # сбрасываем статус
        self.last_error.pop(connection_id, None)
    
    async def stop_connection(self, connection_id: int):
        """Останавливает фоновое подключение"""
        if connection_id in self.active_connections:
            print(f"🛑 Остановка WebSocket подключения {connection_id}")
            task = self.active_connections[connection_id]
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                print(f"✅ Задача для подключения {connection_id} отменена")
            except Exception as e:
                print(f"⚠️ Ошибка при отмене задачи {connection_id}: {e}")
            finally:
                if connection_id in self.active_connections:
                    del self.active_connections[connection_id]
        else:
            print(f"ℹ️ Подключение {connection_id} не найдено для остановки")
    
    async def _websocket_client(self, connection_id: int, url: str, access_key: str):
        """Фоновый WebSocket клиент"""
        print(f"🚀 Запуск WebSocket клиента для подключения {connection_id} к {url}")
        
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                print(f"🔌 Попытка подключения {retry_count + 1}/{max_retries} к {url}...")
                async with websockets.connect(url) as websocket:
                    print(f"✅ WebSocket соединение установлено для {connection_id}")
                    retry_count = 0
                    
                    # Ждем сообщение о необходимости авторизации
                    auth_message = await websocket.recv()
                    print(f"📨 Получено сообщение авторизации: {auth_message[:100]}...")
                    auth_data = json.loads(auth_message)
                    
                    if auth_data.get("type") == "auth_required":
                        print(f"🔑 Отправляем ключ доступа для {connection_id}")
                        await websocket.send(json.dumps({
                            "type": "auth",
                            "key": access_key
                        }))
                        
                        response = await websocket.recv()
                        print(f"📨 Ответ авторизации: {response[:100]}...")
                        response_data = json.loads(response)
                        
                        if response_data.get("type") == "auth_success":
                            print(f"✅ Подключение {connection_id} авторизовано успешно")
                            self.last_error.pop(connection_id, None)
                        elif response_data.get("type") == "auth_error":
                            print(f"❌ Ошибка авторизации для подключения {connection_id}: {response_data.get('message')}")
                            self.last_error[connection_id] = f"Ошибка авторизации: {response_data.get('message')}"
                            retry_count += 1
                            wait_time = min(30, 5 * retry_count)
                            print(f"⏳ Ждем {wait_time} секунд перед повторной попыткой...")
                            await asyncio.sleep(wait_time)
                            continue
                        else:
                            print(f"⚠️ Неожиданный ответ авторизации для подключения {connection_id}")
                            self.last_error[connection_id] = "Неожиданный ответ авторизации"
                            retry_count += 1
                            wait_time = min(30, 5 * retry_count)
                            await asyncio.sleep(wait_time)
                            continue
                    
                    # Ждем подтверждение подключения
                    connected_message = await websocket.recv()
                    print(f"📨 Сообщение подключения: {connected_message[:100]}...")
                    connected_data = json.loads(connected_message)
                    
                    if connected_data.get("type") == "connected":
                        print(f"🔗 Подключение {connection_id} установлено")
                    
                    # Основной цикл получения данных
                    print(f"📡 Начинаем получение данных для {connection_id}")
                    while True:
                        try:
                            message = await websocket.recv()
                            print(f"📨 Получены данные для {connection_id}: {message[:100]}...")
                            await self._save_data(connection_id, url, message)
                        except websockets.exceptions.ConnectionClosed:
                            print(f"🔌 Подключение {connection_id} разорвано")
                            self.last_error[connection_id] = "Подключение разорвано"
                            break
                        except Exception as e:
                            print(f"❌ Ошибка получения данных для подключения {connection_id}: {e}")
                            self.last_error[connection_id] = f"Ошибка получения данных: {e}"
                            break
                            
            except Exception as e:
                print(f"❌ Ошибка подключения {connection_id}: {e}")
                self.last_error[connection_id] = f"Ошибка подключения: {e}"
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(30, 5 * retry_count)
                    print(f"⏳ Ждем {wait_time} секунд перед повторной попыткой...")
                    await asyncio.sleep(wait_time)
                else:
                    print(f"💥 Максимальное количество попыток исчерпано для {connection_id}")
                    break
    
    async def _save_data(self, connection_id: int, url: str, data: str):
        """Сохраняет полученные данные в БД"""
        db = SessionLocal()
        try:
            websocket_data = WebSocketData(
                connection_id=connection_id,
                server_url=url,
                data=data
            )
            db.add(websocket_data)
            db.commit()
            print(f"💾 Сохранены данные для подключения {connection_id}: {data[:100]}...")
            
            saved_count = db.query(WebSocketData).filter(WebSocketData.connection_id == connection_id).count()
            print(f"📊 Всего записей для подключения {connection_id}: {saved_count}")
            # отмечаем время последнего принятого сообщения
            self.last_received_at[connection_id] = datetime.utcnow()
            # очищаем ошибку при успешном получении
            self.last_error.pop(connection_id, None)
            
        except Exception as e:
            print(f"❌ Ошибка сохранения данных для подключения {connection_id}: {e}")
            db.rollback()
        finally:
            db.close()

# Создаем глобальный менеджер
websocket_manager = WebSocketManager()

# Получаем абсолютный путь к папке admin
ADMIN_DIR = os.path.dirname(os.path.abspath(__file__))

# Подключаем статические файлы
app.mount("/static", StaticFiles(directory=os.path.join(ADMIN_DIR, "static")), name="static")

# Настраиваем шаблоны
templates = Jinja2Templates(directory=os.path.join(ADMIN_DIR, "templates"))

# Функция для получения сессии БД
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Функции для работы с пользователями
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, hashed: str) -> bool:
    return hash_password(password) == hashed

def create_default_user():
    db = SessionLocal()
    try:
        existing_user = db.query(User).filter(User.username == "admin").first()
        if not existing_user:
            admin_user = User(
                username="admin",
                password_hash=hash_password("admin"),
                is_active=True
            )
            db.add(admin_user)
            db.commit()
            print("Default user 'admin' with password 'admin' created")
    except Exception as e:
        print(f"Error creating default user: {e}")
        db.rollback()
    finally:
        db.close()

# Создаем дефолтного пользователя при запуске
create_default_user()

# Функции для работы с сессиями
def create_session(user_id: int, db) -> str:
    session_id = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(hours=24)
    
    session = Session(
        session_id=session_id,
        user_id=user_id,
        expires_at=expires_at
    )
    db.add(session)
    db.commit()
    return session_id

def get_current_user(request: Request, db) -> Optional[User]:
    session_id = request.cookies.get("session_id")
    if not session_id:
        return None
    
    session = db.query(Session).filter(
        Session.session_id == session_id,
        Session.expires_at > datetime.utcnow()
    ).first()
    
    if not session:
        return None
    
    user = db.query(User).filter(User.id == session.user_id, User.is_active == True).first()
    return user

def require_auth(request: Request, db) -> User:
    user = get_current_user(request, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required"
        )
    return user

# Очистка устаревших сессий
def cleanup_expired_sessions():
    db = SessionLocal()
    try:
        expired_sessions = db.query(Session).filter(Session.expires_at <= datetime.utcnow()).all()
        for session in expired_sessions:
            db.delete(session)
        db.commit()
    except Exception as e:
        print(f"Error cleaning up sessions: {e}")
        db.rollback()
    finally:
        db.close()

# API эндпоинты для авторизации
@app.post("/api/login")
def login(login_data: LoginRequest):
    db = SessionLocal()
    try:
        user = db.query(User).filter(
            User.username == login_data.username,
            User.is_active == True
        ).first()
        
        if not user or not verify_password(login_data.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials"
            )
        
        session_id = create_session(user.id, db)
        
        response = {"message": "Login successful"}
        response_obj = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
        response_obj.set_cookie(
            key="session_id",
            value=session_id,
            httponly=True,
            max_age=86400,
            secure=False,
            samesite="lax"
        )
        return response_obj
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Login error: {str(e)}")
    finally:
        db.close()

@app.post("/api/logout")
def logout(request: Request):
    db = SessionLocal()
    try:
        session_id = request.cookies.get("session_id")
        if session_id:
            session = db.query(Session).filter(Session.session_id == session_id).first()
            if session:
                db.delete(session)
                db.commit()
        
        response = RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
        response.delete_cookie("session_id")
        return response
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Logout error: {str(e)}")
    finally:
        db.close()

# Защищенные API эндпоинты для управления подключениями
@app.get("/api/connections", response_model=list[ConnectionResponse])
def get_connections(request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connections = db.query(Connection).filter(Connection.is_active == True).all()
        return connections
    finally:
        db.close()

@app.get("/api/connections/all", response_model=list[ConnectionResponse])
def get_all_connections(request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connections = db.query(Connection).all()
        return connections
    finally:
        db.close()

@app.post("/api/connections", response_model=ConnectionResponse)
def create_connection(connection: ConnectionCreate, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        existing = db.query(Connection).filter(Connection.url == connection.url).first()
        if existing:
            if connection.name is not None:
                existing.name = connection.name
            existing.is_active = True
            db.commit()
            db.refresh(existing)
            print(f"🔄 Обновлено существующее подключение {existing.id}: {existing.url}")
            return existing
        
        db_connection = Connection(url=connection.url, name=connection.name)
        db.add(db_connection)
        db.commit()
        db.refresh(db_connection)
        print(f"🆕 Создано новое подключение {db_connection.id}: {db_connection.url}")
        
        return db_connection
    except Exception as e:
        db.rollback()
        if "already exists" in str(e):
            raise HTTPException(status_code=400, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.delete("/api/connections/{connection_id}")
async def delete_connection(connection_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connection = db.query(Connection).filter(Connection.id == connection_id).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Connection not found")
        
        await websocket_manager.stop_connection(connection_id)
        
        db.delete(connection)
        db.commit()
        return {"message": "Connection deleted successfully"}
    except Exception as e:
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.patch("/api/connections/{connection_id}/activate")
def activate_connection(connection_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connection = db.query(Connection).filter(Connection.id == connection_id).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Connection not found")
        
        connection.is_active = True
        db.commit()
        return {"message": "Connection activated successfully"}
    except Exception as e:
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

# API для управления ключами доступа к WebSocket серверам
@app.post("/api/websocket-keys", response_model=WebSocketKeyResponse)
async def create_websocket_key(key_data: WebSocketKeyCreate, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        print(f"🔑 Создание ключа для подключения {key_data.connection_id}")
        
        connection = db.query(Connection).filter(Connection.id == key_data.connection_id).first()
        if not connection:
            print(f"❌ Подключение {key_data.connection_id} не найдено")
            raise HTTPException(status_code=404, detail="Connection not found")
        
        print(f"✅ Подключение найдено: {connection.url}")
        
        # Перед сохранением ключа пробуем авторизоваться на сервере
        try:
            import websockets as wsclient
            async with wsclient.connect(connection.url) as ws:
                # ожидаем запрос авторизации
                try:
                    auth_prompt_raw = await ws.recv()
                    auth_prompt = json.loads(auth_prompt_raw)
                except Exception:
                    raise HTTPException(status_code=400, detail="Сервер не запрашивает авторизацию")

                if auth_prompt.get("type") != "auth_required":
                    raise HTTPException(status_code=400, detail="Неожиданный протокол авторизации")

                # отправляем ключ
                await ws.send(json.dumps({"type": "auth", "key": key_data.access_key}))
                # читаем ответ
                try:
                    auth_resp_raw = await ws.recv()
                    auth_resp = json.loads(auth_resp_raw)
                except Exception:
                    raise HTTPException(status_code=400, detail="Нет ответа на авторизацию")

                if auth_resp.get("type") != "auth_success":
                    msg = auth_resp.get("message") or "Неизвестная ошибка авторизации"
                    raise HTTPException(status_code=401, detail=f"Неверный ключ: {msg}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Ошибка подключения к серверу: {e}")

        # Если авторизация успешна — сохраняем/обновляем ключ и запускаем фон
        existing_key = db.query(WebSocketKey).filter(WebSocketKey.connection_id == key_data.connection_id).first()
        if existing_key:
            print(f"🔄 Обновляем существующий ключ для подключения {key_data.connection_id}")
            existing_key.access_key = key_data.access_key
            db.commit()
            db.refresh(existing_key)
        else:
            print(f"🆕 Создаем новый ключ для подключения {key_data.connection_id}")
            websocket_key = WebSocketKey(
                connection_id=key_data.connection_id,
                access_key=key_data.access_key
            )
            db.add(websocket_key)
            db.commit()
            db.refresh(websocket_key)
            print(f"✅ Ключ создан с ID {websocket_key.id}")

        print(f"🚀 Перезапускаем/запускаем WebSocket подключение для {connection.id}")
        await websocket_manager.start_connection(
            connection.id,
            connection.url,
            key_data.access_key
        )

        # Возвращаем актуальную запись
        saved = db.query(WebSocketKey).filter(WebSocketKey.connection_id == key_data.connection_id).first()
        return saved
    except Exception as e:
        print(f"❌ Ошибка создания ключа: {e}")
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.get("/api/websocket-keys/{connection_id}")
def get_websocket_key(connection_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        key = db.query(WebSocketKey).filter(WebSocketKey.connection_id == connection_id).first()
        if not key:
            raise HTTPException(status_code=404, detail="Key not found")
        return {"connection_id": key.connection_id, "has_key": True}
    except Exception as e:
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.delete("/api/websocket-keys/{connection_id}")
async def delete_websocket_key(connection_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        key = db.query(WebSocketKey).filter(WebSocketKey.connection_id == connection_id).first()
        if not key:
            raise HTTPException(status_code=404, detail="Key not found")
        
        await websocket_manager.stop_connection(connection_id)
        
        db.delete(key)
        db.commit()
        return {"message": "Key deleted successfully"}
    except Exception as e:
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

# API для работы с данными WebSocket
@app.post("/api/websocket-data", response_model=WebSocketDataResponse)
def save_websocket_data(data: WebSocketDataCreate, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connection = db.query(Connection).filter(Connection.id == data.connection_id).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Connection not found")
        
        websocket_data = WebSocketData(
            connection_id=data.connection_id,
            server_url=data.server_url,
            data=data.data
        )
        db.add(websocket_data)
        db.commit()
        db.refresh(websocket_data)
        return websocket_data
    except Exception as e:
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.get("/api/websocket-data", response_model=list[WebSocketDataResponse])
def get_websocket_data(
    connection_id: Optional[int] = None,
    limit: int = 100,
    request: Request = None,
    db=Depends(get_db)
):
    require_auth(request, db)
    try:
        query = db.query(WebSocketData)
        
        if connection_id:
            query = query.filter(WebSocketData.connection_id == connection_id)
        
        query = query.order_by(WebSocketData.received_at.desc())
        
        data = query.limit(limit).all()
        return data
    finally:
        db.close()

@app.get("/api/websocket-data/{data_id}", response_model=WebSocketDataResponse)
def get_websocket_data_by_id(data_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        data = db.query(WebSocketData).filter(WebSocketData.id == data_id).first()
        if not data:
            raise HTTPException(status_code=404, detail="Data not found")
        return data
    finally:
        db.close()

@app.delete("/api/websocket-data/{data_id}")
def delete_websocket_data(data_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        data = db.query(WebSocketData).filter(WebSocketData.id == data_id).first()
        if not data:
            raise HTTPException(status_code=404, detail="Data not found")
        
        db.delete(data)
        db.commit()
        return {"message": "Data deleted successfully"}
    except Exception as e:
        db.rollback()
        if "not found" in str(e):
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

@app.delete("/api/websocket-data")
def clear_all_websocket_data(request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        db.query(WebSocketData).delete()
        db.commit()
        return {"message": "All data cleared successfully"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        db.close()

# Страницы
@app.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/")
def index(request: Request, db=Depends(get_db)):
    try:
        user = require_auth(request, db)
        return templates.TemplateResponse("index.html", {"request": request, "username": user.username})
    except HTTPException:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)

@app.get("/machine/{connection_id}")
def machine_detail(request: Request, connection_id: int, db=Depends(get_db)):
    try:
        user = require_auth(request, db)
        connection = db.query(Connection).filter(Connection.id == connection_id).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Connection not found")
        return templates.TemplateResponse("machine.html", {
            "request": request, 
            "username": user.username,
            "connection": connection
        })
    except HTTPException:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)

@app.get("/api/machine/{connection_id}/data-examples")
def get_machine_data_examples(connection_id: int, limit: int = 10, request: Request = None, db=Depends(get_db)):
    require_auth(request, db)
    try:
        # Получаем последние данные для станка
        data = db.query(WebSocketData).filter(
            WebSocketData.connection_id == connection_id
        ).order_by(WebSocketData.received_at.desc()).limit(limit).all()
        
        examples = []
        for item in data:
            try:
                parsed_data = json.loads(item.data)
                examples.append({
                    "id": item.id,
                    "received_at": item.received_at.isoformat(),
                    "data": parsed_data
                })
            except json.JSONDecodeError:
                # Если данные не JSON, пропускаем
                continue
        
        return {"examples": examples}
    finally:
        db.close()

@app.post("/api/machine/{connection_id}/train-model")
async def train_machine_model(connection_id: int, request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        # Проверяем, что подключение существует
        connection = db.query(Connection).filter(Connection.id == connection_id).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Connection not found")
        
        # Получаем достаточно данных для построения 1-секундных окон (FS=25600)
        # Берем последние 30000 записей и упорядочим по времени по возрастанию
        raw_data = db.query(WebSocketData).filter(
            WebSocketData.connection_id == connection_id
        ).order_by(WebSocketData.received_at.desc()).limit(30000).all()
        data = list(reversed(raw_data))
        
        if not data:
            raise HTTPException(status_code=400, detail="Нет данных для обучения модели")
        
        # Вспомогательная функция: плоское представление вложенных структур
        def _flatten(prefix: str, obj: Any, out: Dict[str, Any]):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    _flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
            elif isinstance(obj, list):
                # массивы сериализуем как строки или берем первые скаляры, если применимо
                out[prefix] = json.dumps(obj, ensure_ascii=False)
            else:
                out[prefix] = obj

        # Генерация датасета из сохраненных rst-сообщений
        dataset_rows: List[Dict[str, Any]] = []
        for item in data:
            try:
                raw = json.loads(item.data)
            except json.JSONDecodeError:
                continue

            # Если структура содержит ключ rst — берем его как основу
            rst_payload = raw.get("rst", raw)

            flat: Dict[str, Any] = {}
            _flatten("", rst_payload, flat)

            # Попытка аккуратно извлечь признаки модели
            # Приоритет — прямые ключи, затем возможные вложенные
            def _first_non_none(keys: List[str]) -> Optional[Any]:
                for key in keys:
                    if key in flat and flat[key] is not None:
                        return flat[key]
                return None

            r_dq_dom_amp = _first_non_none([
                "r_dq_dom_amp",
                "features.r_dq_dom_amp",
                "signals.r_dq_dom_amp",
            ])
            r_dq_dom_freq_hz = _first_non_none([
                "r_dq_dom_freq_hz",
                "features.r_dq_dom_freq_hz",
                "signals.r_dq_dom_freq_hz",
            ])
            time_value = _first_non_none([
                "time",
                "timestamp",
                "meta.time",
                "meta.timestamp",
            ])

            row: Dict[str, Any] = {
                "r_dq_dom_amp": r_dq_dom_amp,
                "r_dq_dom_freq_hz": r_dq_dom_freq_hz,
                "time": time_value if time_value is not None else item.received_at.timestamp(),
            }

            # Добавляем остальные плоские числовые поля как потенциальные таргеты
            for k, v in flat.items():
                if k in ("r_dq_dom_amp", "r_dq_dom_freq_hz", "time"):
                    continue
                # сохраняем только простые числовые значения
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    row[k] = v

            # Пропускаем строку, если ключевые фичи отсутствуют
            if row["r_dq_dom_amp"] is None or row["r_dq_dom_freq_hz"] is None:
                continue

            dataset_rows.append(row)

        # Если не удалось извлечь признаки, пробуем отправить сырые токи R/S/T в ML-сервис
        if not dataset_rows:
            rst_rows = []
            for item in data:
                try:
                    raw = json.loads(item.data)
                except json.JSONDecodeError:
                    continue
                payload = raw.get("rst", raw)
                # поддержка как строковых, так и числовых значений
                def _to_float(v):
                    try:
                        return float(v)
                    except Exception:
                        return None
                r = _to_float(payload.get("current_R"))
                s = _to_float(payload.get("current_S"))
                t = _to_float(payload.get("current_T"))
                if r is None or s is None or t is None:
                    continue
                rst_rows.append({
                    "current_R": r,
                    "current_S": s,
                    "current_T": t,
                })

            # Отправляем сырые токи (если есть) или пустой список — ML построит датасет сам (CSV fallback)
            import httpx
            ml_service_url = "http://ml:8010"
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    response = await client.post(
                        f"{ml_service_url}/train",
                        json={
                            "machine_id": f"connection_{connection_id}",
                            "data": rst_rows if rst_rows else [],
                            "feature_columns": [],
                        }
                    )
                if response.status_code == 200:
                    result = response.json()
                    return {
                        "status": "success",
                        "message": "Модель обучена успешно!",
                        "details": result
                    }
                else:
                    error_detail = response.json().get("detail", "Неизвестная ошибка")
                    raise HTTPException(status_code=400, detail=f"Ошибка ML сервиса: {error_detail}")
            except httpx.RequestError as e:
                raise HTTPException(status_code=500, detail=f"Не удалось подключиться к ML сервису: {e}")
        
        # Отправляем данные в ML сервис
        import httpx
        ml_service_url = "http://ml:8010"
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{ml_service_url}/train",
                    json={
                        "machine_id": f"connection_{connection_id}",
                        "data": dataset_rows,
                        "feature_columns": ["r_dq_dom_amp", "r_dq_dom_freq_hz", "time"]
                    }
                )
                
                if response.status_code == 200:
                    result = response.json()
                    return {
                        "status": "success",
                        "message": "Модель обучена успешно!",
                        "details": result
                    }
                else:
                    error_detail = response.json().get("detail", "Неизвестная ошибка")
                    raise HTTPException(status_code=400, detail=f"Ошибка ML сервиса: {error_detail}")
                    
        except httpx.RequestError as e:
            raise HTTPException(status_code=500, detail=f"Не удалось подключиться к ML сервису: {e}")
            
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка обучения модели: {str(e)}")
    finally:
        db.close()

@app.get("/health")
def health():
    return {"status": "healthy"}

@app.get("/api/test-simple")
def test_simple():
    return {"message": "Test endpoint works"}

@app.get("/api/debug-simple")
def debug_simple():
    """Простой эндпоинт для отладки без авторизации"""
    return {
        "message": "Debug endpoint works",
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/api/debug")
def debug_info(request: Request, db=Depends(get_db)):
    require_auth(request, db)
    try:
        connections = db.query(Connection).all()
        keys = db.query(WebSocketKey).all()
        data_count = db.query(WebSocketData).count()
        
        recent_data = db.query(WebSocketData).order_by(WebSocketData.received_at.desc()).limit(5).all()
        
        return {
            "connections": len(connections),
            "keys": len(keys),
            "data_count": data_count,
            "active_websocket_tasks": len(websocket_manager.active_connections),
            "connections_detail": [
                {
                    "id": c.id,
                    "url": c.url,
                    "is_active": c.is_active,
                    "has_key": any(k.connection_id == c.id for k in keys),
                    "last_received_at": (websocket_manager.last_received_at.get(c.id).isoformat() if websocket_manager.last_received_at.get(c.id) else None),
                    "last_error": websocket_manager.last_error.get(c.id)
                } for c in connections
            ],
            "recent_data": [
                {
                    "id": d.id,
                    "connection_id": d.connection_id,
                    "received_at": d.received_at.isoformat(),
                    "data_preview": d.data[:100] + "..." if len(d.data) > 100 else d.data
                } for d in recent_data
            ]
        }
    finally:
        db.close()

@app.get("/api/debug/tasks")
def debug_tasks(request: Request, db=Depends(get_db)):
    require_auth(request, db)
    return {
        "active_tasks": list(websocket_manager.active_connections.keys()),
        "active_connections_in_db": [
            c.id for c in db.query(Connection).filter(Connection.is_active == True).all()
        ]
    }

@app.get("/api/test-websocket")
async def test_websocket():
    """Тест WebSocket подключения"""
    try:
        import websockets
        url = "ws://127.0.0.1:8000/ws/stream"
        
        print(f"🧪 Тестируем подключение к {url}")
        
        async with websockets.connect(url) as websocket:
            print("✅ WebSocket соединение установлено")
            
            auth_message = await websocket.recv()
            print(f"📨 Получено: {auth_message}")
            
            await websocket.send(json.dumps({"type": "auth", "key": "oil2024"}))
            print("🔑 Отправлен ключ доступа")
            
            response = await websocket.recv()
            print(f"📨 Ответ: {response}")
            
            connected = await websocket.recv()
            print(f"📨 Подключение: {connected}")
            
            data = await websocket.recv()
            print(f"📨 Данные: {data}")
            
            return {
                "status": "success",
                "auth_message": auth_message,
                "auth_response": response,
                "connected_message": connected,
                "data": data
            }
            
    except Exception as e:
        print(f"❌ Ошибка теста: {e}")
        return {"status": "error", "message": str(e)}

# Периодическая очистка сессий
@app.on_event("startup")
async def startup_event():
    print("🚀 Запуск admin сервера с PostgreSQL...")
    
    # Очищаем все активные подключения при старте
    print("🛑 Остановка всех активных WebSocket подключений...")
    for connection_id in list(websocket_manager.active_connections.keys()):
        await websocket_manager.stop_connection(connection_id)
    
    cleanup_expired_sessions()
    
    # Запускаем все активные подключения
    db = SessionLocal()
    try:
        active_connections = db.query(Connection).filter(Connection.is_active == True).all()
        print(f"📋 Найдено {len(active_connections)} активных подключений")
        
        for connection in active_connections:
            key = db.query(WebSocketKey).filter(WebSocketKey.connection_id == connection.id).first()
            if key:
                print(f"🚀 Запускаем фоновое подключение к {connection.url}")
                asyncio.create_task(websocket_manager.start_connection(
                    connection.id, 
                    connection.url, 
                    key.access_key
                ))
            else:
                print(f"⚠️ Подключение {connection.id} не имеет ключа доступа")
    except Exception as e:
        print(f"❌ Ошибка запуска подключений: {e}")
    finally:
        db.close()
    
    print("✅ Admin сервер с PostgreSQL запущен")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8001, reload=False)
