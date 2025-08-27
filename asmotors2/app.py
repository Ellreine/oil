import os
import csv
import json
import asyncio
import hashlib
from pathlib import Path
from contextlib import suppress
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, status
from starlette.websockets import WebSocketState

app = FastAPI(title="Oil Producer2", version="0.4.0")

# Конфиг источника: управляется ТОЛЬКО на стороне сервиса
STREAM_FILE = os.getenv("STREAM_FILE", "asmotors2/current_1.csv")
SAMPLE_RATE_HZ = float(os.getenv("SAMPLE_RATE_HZ", "25600"))
STREAM_HAS_HEADER = os.getenv("STREAM_HAS_HEADER", "true").lower() == "true"
STREAM_DELIMITER = os.getenv("STREAM_DELIMITER", ",")

# Конфиг аутентификации
ACCESS_KEY = os.getenv("ACCESS_KEY", "oil2025")  # Ключ доступа по умолчанию
ACCESS_KEY_HASH = hashlib.sha256(ACCESS_KEY.encode()).hexdigest()

# Хранилище авторизованных клиентов (в памяти)
authorized_clients: set[str] = set()


def resolve_path(p: str) -> Path:
	"""Преобразует путь в абсолютный Path объект"""
	pp = Path(p)
	if pp.is_absolute():
		return pp
	else:
		# Для относительных путей используем текущую рабочую директорию
		return Path.cwd() / pp


def verify_access_key(key: str) -> bool:
	"""Проверяет ключ доступа"""
	return hashlib.sha256(key.encode()).hexdigest() == ACCESS_KEY_HASH


def get_client_id(websocket: WebSocket) -> str:
	"""Генерирует уникальный ID клиента"""
	return f"{websocket.client.host}:{websocket.client.port}"


class ConnectionManager:
	def __init__(self):
		self._clients: set[WebSocket] = set()

	async def connect(self, ws: WebSocket):
		await ws.accept()
		self._clients.add(ws)

	def disconnect(self, ws: WebSocket):
		self._clients.discard(ws)
		# Удаляем из авторизованных при отключении
		client_id = get_client_id(ws)
		authorized_clients.discard(client_id)

	async def broadcast(self, message: str):
		if not self._clients:
			return
		stale = []
		for ws in list(self._clients):
			try:
				await ws.send_text(message)
			except Exception:
				stale.append(ws)
		for ws in stale:
			self.disconnect(ws)


manager = ConnectionManager()


async def stream_producer():
	path = resolve_path(STREAM_FILE)
	while True:
		try:
			if not path.exists():
				await manager.broadcast(json.dumps({"error": f"file not found: {str(path)}"}, ensure_ascii=False))
				await asyncio.sleep(1.0)
				continue

			with path.open("r", newline="", encoding="utf-8") as f:
				if STREAM_HAS_HEADER:
					reader = csv.DictReader(f, delimiter=STREAM_DELIMITER)
					for row in reader:
						await manager.broadcast(json.dumps(row, ensure_ascii=False))
						await asyncio.sleep(1.0 / SAMPLE_RATE_HZ)
				else:
					reader = csv.reader(f, delimiter=STREAM_DELIMITER)
					for row in reader:
						await manager.broadcast(json.dumps(row, ensure_ascii=False))
						await asyncio.sleep(1.0 / SAMPLE_RATE_HZ)

			# Непрерывный режим — после EOF начинаем сначала
		except asyncio.CancelledError:
			break
		except Exception as e:
			await manager.broadcast(json.dumps({"error": str(e)}, ensure_ascii=False))
			await asyncio.sleep(1.0)


@app.on_event("startup")
async def _startup():
	app.state.producer_task = asyncio.create_task(stream_producer())


@app.on_event("shutdown")
async def _shutdown():
	task = getattr(app.state, "producer_task", None)
	if task:
		task.cancel()
		with suppress(asyncio.CancelledError):
			await task


@app.get("/")
def root():
	return {
		"status": "ok",
		"source": str(resolve_path(STREAM_FILE)),
		"sample_rate_hz": SAMPLE_RATE_HZ,
		"has_header": STREAM_HAS_HEADER,
		"auth_required": True,
	}


@app.get("/health")
def health():
	return {"status": "healthy"}


@app.websocket("/ws/stream")
async def ws_stream(websocket: WebSocket):
	await websocket.accept()
	
	client_id = get_client_id(websocket)
	
	try:
		# Проверяем, авторизован ли клиент
		if client_id not in authorized_clients:
			# Отправляем запрос на авторизацию
			await websocket.send_text(json.dumps({
				"type": "auth_required",
				"message": "Требуется авторизация. Отправьте ключ доступа."
			}))
			
			# Ждем ключ от клиента
			try:
				auth_message = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
				auth_data = json.loads(auth_message)
				
				if auth_data.get("type") == "auth" and "key" in auth_data:
					key = auth_data["key"]
					if verify_access_key(key):
						authorized_clients.add(client_id)
						await websocket.send_text(json.dumps({
							"type": "auth_success",
							"message": "Авторизация успешна"
						}))
					else:
						await websocket.send_text(json.dumps({
							"type": "auth_error",
							"message": "Неверный ключ доступа"
						}))
						return
				else:
					await websocket.send_text(json.dumps({
						"type": "auth_error",
						"message": "Неверный формат сообщения авторизации"
					}))
					return
			except asyncio.TimeoutError:
				await websocket.send_text(json.dumps({
					"type": "auth_error",
					"message": "Таймаут авторизации"
				}))
				return
			except json.JSONDecodeError:
				await websocket.send_text(json.dumps({
					"type": "auth_error",
					"message": "Неверный формат JSON"
				}))
				return
		
		# Клиент авторизован - добавляем в менеджер
		manager._clients.add(websocket)
		
		# Отправляем подтверждение подключения
		await websocket.send_text(json.dumps({
			"type": "connected",
			"message": "Подключение установлено"
		}))
		
		# Держим соединение живым и отслеживаем разрыв
		while websocket.client_state == WebSocketState.CONNECTED:
			try:
				await asyncio.wait_for(websocket.receive_text(), timeout=60)
			except asyncio.TimeoutError:
				continue
				
	except WebSocketDisconnect:
		pass
	finally:
		manager.disconnect(websocket)


if __name__ == "__main__":
	import uvicorn
	uvicorn.run("app:app", host="0.0.0.0", port=8003, reload=True)