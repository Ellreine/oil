// Константы
const defaultUrl = "ws://" + location.hostname + ":8000/ws/stream";

// Глобальные переменные
let conns = new Map();
let seq = 0;
let grid = null;

// Инициализация приложения
function init() {
    grid = document.getElementById('connections');
    grid.innerHTML = '';
    conns.clear();
    seq = 0;
    
    loadConnections();
}

// Загрузка подключений из БД
async function loadConnections() {
    try {
        const response = await fetch('/api/connections');
        if (!response.ok) throw new Error('Failed to load connections');
        
        const connections = await response.json();
        
        if (connections.length === 0) {
            grid.innerHTML = '<div class="no-connections">Нет активных подключений</div>';
            return;
        }
        
        // Очищаем существующие карточки
        grid.innerHTML = '';
        conns.clear();
        
        connections.forEach(conn => {
            createConnectionCard(conn);
        });
        
        // Очищаем возможные дублирующие карточки
        cleanupDuplicateCards();
    } catch (error) {
        console.error('Error loading connections:', error);
        grid.innerHTML = '<div class="error">Ошибка загрузки подключений</div>';
    }
}

// Создание карточки подключения
function createConnectionCard(conn) {
    // Проверяем, не существует ли уже карточка для этого подключения
    if (document.getElementById(`conn-${conn.id}`)) {
        console.log(`Карточка для подключения ${conn.id} уже существует, пропускаем`);
        return;
    }
    
    const card = document.createElement('div');
    card.className = 'connection-card';
    card.id = `conn-${conn.id}`;
    
    const statusClass = conn.has_key && conn.is_active ? 'connected' : (conn.has_key ? 'inactive' : 'no-key');
    const statusText = (() => {
        if (conn.last_error) return 'Ошибка';
        if (conn.has_key && conn.is_active) return 'Подключено';
        if (conn.has_key && !conn.is_active) return 'Неактивно';
        return 'Нет ключа';
    })();

    card.innerHTML = `
        <div class="card-header">
            <h3>${conn.name || 'Подключение'}</h3>
            <span class="status ${statusClass}">${statusText}</span>
        </div>
        <div class="card-body">
            <p><strong>URL:</strong> ${conn.url}</p>
            <p><strong>ID:</strong> ${conn.id}</p>
            <p><strong>Создано:</strong> ${new Date(conn.created_at).toLocaleString()}</p>
            ${conn.last_error ? `<p class="error-text">${conn.last_error}</p>` : ''}
            ${conn.has_key ? `<p><strong>Последние данные:</strong> ${conn.last_received_at ? new Date(conn.last_received_at).toLocaleString() : 'нет'}</p>` : ''}
        </div>
        <div class="card-actions">
            <button onclick="removeConnection(${conn.id})" class="btn-remove">Удалить</button>
            <button onclick="setAccessKey(${conn.id})" class="btn-key">Ключ доступа</button>
            <a href="/machine/${conn.id}" class="btn-detail">📊 Детали</a>
        </div>
    `;
    
    grid.appendChild(card);
    conns.set(conn.id, conn);
}

// Добавление нового подключения
async function btnAdd() {
    const urlInput = document.getElementById('wsUrl');
    const nameInput = document.getElementById('wsName');
    const url = urlInput.value.trim();
    const customName = (nameInput?.value || '').trim();
    
    if (!url) {
        alert('Введите URL WebSocket сервера');
        return;
    }
    
    // Проверяем, не существует ли уже такое подключение в текущем списке
    const exists = Array.from(conns.values()).some(conn => conn.url === url);
    if (exists) {
        alert('Подключение с таким URL уже существует');
        return;
    }
    
    try {
        const response = await fetch('/api/connections', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                url: url,
                name: customName || `Подключение ${++seq}`
            })
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to create connection');
        }
        
        const connection = await response.json();
        
        // Проверяем, не была ли уже создана карточка для этого подключения
        if (!document.getElementById(`conn-${connection.id}`)) {
            createConnectionCard(connection);
            alert('Новое подключение создано!');
        } else {
            alert('Подключение обновлено!');
        }
        
        // Очищаем возможные дублирующие карточки
        cleanupDuplicateCards();
        
        urlInput.value = '';
        if (nameInput) nameInput.value = '';
        
        // Показываем диалог для ввода ключа доступа
        setAccessKey(connection.id);
        
    } catch (error) {
        console.error('Error creating connection:', error);
        alert('Ошибка создания подключения: ' + error.message);
    }
}

// Удаление подключения
async function removeConnection(connectionId) {
    if (!confirm('Удалить это подключение?')) return;
    
    try {
        const response = await fetch(`/api/connections/${connectionId}`, {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to delete connection');
        }
        
        // Удаляем карточку из UI
        const card = document.getElementById(`conn-${connectionId}`);
        if (card) {
            card.remove();
        }
        conns.delete(connectionId);
        
        // Если нет подключений, показываем сообщение
        if (conns.size === 0) {
            grid.innerHTML = '<div class="no-connections">Нет активных подключений</div>';
        }
        
    } catch (error) {
        console.error('Error removing connection:', error);
        alert('Ошибка удаления подключения: ' + error.message);
    }
}

// Установка ключа доступа
async function setAccessKey(connectionId) {
    const key = prompt('Введите ключ доступа для этого сервера:');
    if (!key) return;
    
    try {
        const response = await fetch('/api/websocket-keys', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                connection_id: connectionId,
                access_key: key
            })
        });
        
        if (!response.ok) {
            const error = await response.json();
            alert('Ошибка авторизации: ' + (error.detail || 'Не удалось сохранить ключ'));
            return;
        }
        
        alert('Ключ доступа сохранен и проверен. Фоновое подключение запущено.');
        
    } catch (error) {
        console.error('Error saving access key:', error);
        alert('Ошибка сохранения ключа: ' + error.message);
    }
}

// Обновление списка подключений
async function refreshList() {
    try {
        // Очищаем текущий список
        grid.innerHTML = '';
        conns.clear();
        seq = 0;
        
        // Загружаем подключения заново
        await loadConnections();
    } catch (error) {
        console.error('Error refreshing connections:', error);
        alert('Ошибка обновления списка подключений');
    }
}

// Отладочная информация
async function debugInfo() {
    try {
        const response = await fetch('/api/debug');
        if (!response.ok) throw new Error('Failed to get debug info');
        
        const debug = await response.json();
        console.log('Debug info:', debug);
        
        let message = `📊 Отладочная информация:\n\n`;
        message += `🔗 Подключений: ${debug.connections}\n`;
        message += `🔑 Ключей доступа: ${debug.keys}\n`;
        message += `💾 Записей данных: ${debug.data_count}\n`;
        message += `🔄 Активных WebSocket задач: ${debug.active_websocket_tasks}\n\n`;
        
        if (debug.connections_detail.length > 0) {
            message += `📋 Детали подключений:\n`;
            debug.connections_detail.forEach(conn => {
                message += `  • ID ${conn.id}: ${conn.url} (активно: ${conn.is_active}, ключ: ${conn.has_key}, последн.данные: ${conn.last_received_at || 'нет'}, ошибка: ${conn.last_error || 'нет'})\n`;
            });
        }
        
        if (debug.recent_data.length > 0) {
            message += `\n📨 Последние данные:\n`;
            debug.recent_data.forEach(data => {
                message += `  • ID ${data.id} (подключение ${data.connection_id}): ${data.data_preview}\n`;
                message += `    Время: ${new Date(data.received_at).toLocaleString()}\n`;
            });
        } else {
            message += `\n❌ Данные не найдены!`;
        }
        
        alert(message);
    } catch (error) {
        console.error('Error getting debug info:', error);
        alert('Ошибка получения отладочной информации: ' + error.message);
    }
}

// Проверка состояния подключений
async function checkConnectionsStatus() {
    try {
        const response = await fetch('/api/debug');
        if (!response.ok) throw new Error('Failed to get debug info');
        
        const debug = await response.json();
        
        // Обновляем статус карточек на основе реального состояния
        debug.connections_detail.forEach(connInfo => {
            const card = document.getElementById(`conn-${connInfo.id}`);
            if (card) {
                const statusElement = card.querySelector('.status');
                if (statusElement) {
                    if (connInfo.has_key && connInfo.is_active) {
                        statusElement.textContent = 'Подключено';
                        statusElement.className = 'status connected';
                    } else if (connInfo.has_key && !connInfo.is_active) {
                        statusElement.textContent = 'Неактивно';
                        statusElement.className = 'status inactive';
                    } else {
                        statusElement.textContent = 'Нет ключа';
                        statusElement.className = 'status no-key';
                    }
                }
            }
        });
    } catch (error) {
        console.error('Error checking connections status:', error);
    }
}

// Инициализация модального окна для просмотра данных
function initDataModal() {
    const modal = document.getElementById('dataModal');
    const closeBtn = document.querySelector('.close');
    const viewDataBtn = document.getElementById('viewDataBtn');
    
    // Открытие модального окна
    viewDataBtn.onclick = function() {
        modal.style.display = 'block';
        loadConnectionOptions();
        loadData();
    };
    
    // Закрытие модального окна
    closeBtn.onclick = function() {
        modal.style.display = 'none';
    };
    
    // Закрытие по клику вне модального окна
    window.onclick = function(event) {
        if (event.target == modal) {
            modal.style.display = 'none';
        }
    };
}

// Загрузка опций подключений для фильтра
async function loadConnectionOptions() {
    const select = document.getElementById('connectionFilter');
    select.innerHTML = '<option value="">Все подключения</option>';
    
    try {
        const response = await fetch('/api/connections');
        if (!response.ok) throw new Error('Failed to load connections');
        
        const connections = await response.json();
        connections.forEach(conn => {
            const option = document.createElement('option');
            option.value = conn.id;
            option.textContent = conn.name || conn.url;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Error loading connection options:', error);
    }
}

// Загрузка данных
async function loadData() {
    const connectionId = document.getElementById('connectionFilter').value;
    const limit = 100;
    
    try {
        let url = `/api/websocket-data?limit=${limit}`;
        if (connectionId) {
            url += `&connection_id=${connectionId}`;
        }
        
        console.log('Загружаем данные с URL:', url);
        const response = await fetch(url);
        if (!response.ok) throw new Error('Failed to load data');
        
        const data = await response.json();
        console.log('Получены данные:', data);
        displayData(data);
    } catch (error) {
        console.error('Error loading data:', error);
        document.getElementById('dataTable').innerHTML = '<tr><td colspan="6">Ошибка загрузки данных</td></tr>';
    }
}

// Отображение данных в таблице
function displayData(data) {
    const tbody = document.getElementById('dataTable');
    
    if (data.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6">Нет данных</td></tr>';
        return;
    }
    
    tbody.innerHTML = data.map(item => `
        <tr>
            <td>${item.id}</td>
            <td>${item.connection_id}</td>
            <td>${item.server_url}</td>
            <td>${new Date(item.received_at).toLocaleString()}</td>
            <td><pre>${formatData(item.data)}</pre></td>
            <td>
                <button onclick="deleteDataItem(${item.id})" class="btn-delete">Удалить</button>
            </td>
        </tr>
    `).join('');
}

// Форматирование данных для отображения
function formatData(data) {
    try {
        const parsed = JSON.parse(data);
        return JSON.stringify(parsed, null, 2);
    } catch {
        return data;
    }
}

// Удаление элемента данных
async function deleteDataItem(dataId) {
    if (!confirm('Удалить эту запись?')) return;
    
    try {
        const response = await fetch(`/api/websocket-data/${dataId}`, {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to delete data');
        }
        
        // Перезагружаем данные
        loadData();
        
    } catch (error) {
        console.error('Error deleting data:', error);
        alert('Ошибка удаления данных: ' + error.message);
    }
}

// Очистка всех данных
async function clearAllData() {
    if (!confirm('Удалить ВСЕ данные? Это действие нельзя отменить!')) return;
    
    try {
        const response = await fetch('/api/websocket-data', {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to clear data');
        }
        
        // Перезагружаем данные
        loadData();
        
    } catch (error) {
        console.error('Error clearing data:', error);
        alert('Ошибка очистки данных: ' + error.message);
    }
}

// Очистка дублирующих карточек
function cleanupDuplicateCards() {
    const seenIds = new Set();
    const cards = document.querySelectorAll('.connection-card');
    
    cards.forEach(card => {
        const id = card.id.replace('conn-', '');
        if (seenIds.has(id)) {
            console.log(`Удаляем дублирующую карточку для подключения ${id}`);
            card.remove();
        } else {
            seenIds.add(id);
        }
    });
}

// Инициализация при загрузке страницы
document.addEventListener('DOMContentLoaded', function() {
    init();
    initDataModal();
    
    // Обработчики событий
    document.getElementById('btnAdd').onclick = btnAdd;
    document.getElementById('btnRefresh').onclick = refreshList;
    document.getElementById('debugBtn').onclick = debugInfo;
    document.getElementById('connectionFilter').onchange = loadData;
    document.getElementById('clearAllData').onclick = clearAllData;
    
    // Запускаем периодическую проверку состояния подключений
    setInterval(checkConnectionsStatus, 10000); // Проверяем каждые 10 секунд
});
