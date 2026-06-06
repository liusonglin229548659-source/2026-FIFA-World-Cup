#!/usr/bin/env python3
"""
2026 FIFA世界杯预测 - 后端服务器
功能：用户注册/登录、实时在线统计、管理后台
"""

from flask import Flask, request, jsonify, send_file, send_from_directory
from flask_socketio import SocketIO, emit
import sqlite3
import hashlib
import time
import os
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'wc2026-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

DB_PATH = '/sessions/6a23aa028a859f0b04da1333/work/wc2026.db'
HTML_DIR = '/sessions/6a23aa028a859f0b04da1333/workspace'

# 在线用户追踪
online_users = {}  # {sid: nickname}
online_count = 0
total_registrations = 0
total_visits = 0

def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    db = get_db()
    db.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nickname TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        registered_at TEXT NOT NULL,
        last_login TEXT,
        login_count INTEGER DEFAULT 1
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nickname TEXT,
        ip TEXT,
        visited_at TEXT NOT NULL,
        user_agent TEXT
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS predictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nickname TEXT NOT NULL,
        data TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )''')
    db.commit()
    db.close()

def hash_password(pwd):
    return hashlib.sha256(pwd.encode()).hexdigest()

# ============ API 路由 ============

@app.route('/')
def index():
    return send_file(os.path.join(HTML_DIR, 'worldcup2026.html'))

@app.route('/worldcup2026.html')
def html():
    return send_file(os.path.join(HTML_DIR, 'worldcup2026.html'))

@app.route('/api/register', methods=['POST'])
def register():
    global total_registrations
    data = request.json
    nickname = data.get('nickname', '').strip()
    password = data.get('password', '').strip()

    if not nickname or not password:
        return jsonify({'ok': False, 'msg': '昵称和密码不能为空'})
    if len(nickname) > 20:
        return jsonify({'ok': False, 'msg': '昵称最长20个字符'})
    if len(password) < 3:
        return jsonify({'ok': False, 'msg': '密码至少3个字符'})

    db = get_db()
    try:
        db.execute('INSERT INTO users (nickname, password_hash, registered_at) VALUES (?, ?, ?)',
                   (nickname, hash_password(password), datetime.now().isoformat()))
        db.commit()
        total_registrations += 1
        db.close()
        return jsonify({'ok': True, 'msg': '注册成功'})
    except sqlite3.IntegrityError:
        db.close()
        return jsonify({'ok': False, 'msg': '该昵称已被注册'})

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    nickname = data.get('nickname', '').strip()
    password = data.get('password', '').strip()

    if not nickname or not password:
        return jsonify({'ok': False, 'msg': '昵称和密码不能为空'})

    db = get_db()
    user = db.execute('SELECT * FROM users WHERE nickname=? AND password_hash=?',
                      (nickname, hash_password(password))).fetchone()
    if user:
        db.execute('UPDATE users SET last_login=?, login_count=login_count+1 WHERE id=?',
                   (datetime.now().isoformat(), user['id']))
        db.commit()
        db.close()
        return jsonify({'ok': True, 'msg': '登录成功', 'nickname': nickname})
    else:
        db.close()
        return jsonify({'ok': False, 'msg': '昵称或密码错误'})

@app.route('/api/save_prediction', methods=['POST'])
def save_prediction():
    data = request.json
    nickname = data.get('nickname')
    pred_data = data.get('data')

    if not nickname or not pred_data:
        return jsonify({'ok': False, 'msg': '参数错误'})

    db = get_db()
    existing = db.execute('SELECT id FROM predictions WHERE nickname=?', (nickname,)).fetchone()
    if existing:
        db.execute('UPDATE predictions SET data=?, updated_at=? WHERE nickname=?',
                   (pred_data, datetime.now().isoformat(), nickname))
    else:
        db.execute('INSERT INTO predictions (nickname, data, updated_at) VALUES (?, ?, ?)',
                   (nickname, pred_data, datetime.now().isoformat()))
    db.commit()
    db.close()
    return jsonify({'ok': True, 'msg': '保存成功'})

@app.route('/api/load_prediction', methods=['GET'])
def load_prediction():
    nickname = request.args.get('nickname')
    if not nickname:
        return jsonify({'ok': False, 'data': None})

    db = get_db()
    row = db.execute('SELECT data FROM predictions WHERE nickname=?', (nickname,)).fetchone()
    db.close()
    if row:
        return jsonify({'ok': True, 'data': row['data']})
    return jsonify({'ok': False, 'data': None})

@app.route('/api/stats', methods=['GET'])
def get_stats():
    """公开统计接口"""
    db = get_db()
    user_count = db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    visit_count = db.execute('SELECT COUNT(*) FROM visits').fetchone()[0]
    db.close()
    return jsonify({
        'ok': True,
        'registered_users': user_count,
        'total_visits': visit_count,
        'online_now': len(online_users),
        'total_registrations': total_registrations
    })

@app.route('/api/online', methods=['GET'])
def get_online():
    """获取当前在线人数"""
    return jsonify({'ok': True, 'online': len(online_users)})

# ============ 管理后台 ============

ADMIN_PASSWORD = 'admin123'

@app.route('/admin')
def admin_page():
    return send_file(os.path.join(HTML_DIR, 'admin.html'))

@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    data = request.json
    pwd = data.get('password', '')
    if pwd == ADMIN_PASSWORD:
        return jsonify({'ok': True})
    return jsonify({'ok': False, 'msg': '密码错误'})

@app.route('/api/admin/users', methods=['GET'])
def admin_users():
    db = get_db()
    users = db.execute('SELECT id, nickname, registered_at, last_login, login_count FROM users ORDER BY id DESC').fetchall()
    db.close()
    return jsonify({'ok': True, 'users': [dict(u) for u in users]})

@app.route('/api/admin/visits', methods=['GET'])
def admin_visits():
    db = get_db()
    visits = db.execute('SELECT * FROM visits ORDER BY id DESC LIMIT 100').fetchall()
    db.close()
    return jsonify({'ok': True, 'visits': [dict(v) for v in visits]})

@app.route('/api/admin/stats', methods=['GET'])
def admin_stats():
    db = get_db()
    user_count = db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    visit_count = db.execute('SELECT COUNT(*) FROM visits').fetchone()[0]
    today_visits = db.execute("SELECT COUNT(*) FROM visits WHERE visited_at LIKE ?",
                               (datetime.now().strftime('%Y-%m-%d') + '%',)).fetchone()[0]
    predictions_count = db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0]
    # 最近注册趋势
    recent = db.execute('''SELECT DATE(registered_at) as d, COUNT(*) as c
                           FROM users GROUP BY DATE(registered_at) ORDER BY d DESC LIMIT 7''').fetchall()
    db.close()
    return jsonify({
        'ok': True,
        'total_users': user_count,
        'total_visits': visit_count,
        'today_visits': today_visits,
        'total_predictions': predictions_count,
        'online_now': len(online_users),
        'recent_registrations': [dict(r) for r in recent]
    })

# ============ WebSocket 事件 ============

@socketio.on('connect')
def on_connect():
    global online_count, total_visits
    online_count += 1
    total_visits += 1

    # 记录访问
    ip = request.remote_addr or 'unknown'
    ua = request.headers.get('User-Agent', '')[:200]
    db = get_db()
    db.execute('INSERT INTO visits (ip, visited_at, user_agent) VALUES (?, ?, ?)',
               (ip, datetime.now().isoformat(), ua))
    db.commit()
    db.close()

    # 广播在线人数
    emit('online_update', {'online': online_count}, broadcast=True)
    print(f'[连接] 在线: {online_count}, 总访问: {total_visits}')

@socketio.on('disconnect')
def on_disconnect():
    global online_count
    online_count = max(0, online_count - 1)
    # 移除用户
    sid = request.sid
    if sid in online_users:
        del online_users[sid]
    emit('online_update', {'online': online_count}, broadcast=True)
    print(f'[断开] 在线: {online_count}')

@socketio.on('user_online')
def on_user_online(data):
    nickname = data.get('nickname', '')
    sid = request.sid
    if nickname:
        online_users[sid] = nickname
    emit('online_update', {'online': online_count, 'users': list(online_users.values())}, broadcast=True)

@socketio.on('user_offline')
def on_user_offline():
    sid = request.sid
    if sid in online_users:
        del online_users[sid]
    emit('online_update', {'online': online_count, 'users': list(online_users.values())}, broadcast=True)

@socketio.on('ping')
def on_ping():
    emit('pong', {'online': online_count, 'time': datetime.now().isoformat()})

# ============ 启动 ============

def create_app():
    """工厂函数，用于 gunicorn 部署"""
    init_db()
    return app, socketio

if __name__ == '__main__':
    init_db()
    print('=' * 50)
    print('  2026 FIFA世界杯预测 - 后端服务器')
    print('  管理后台密码: admin123')
    print('  访问 http://localhost:5000')
    print('  管理后台 http://localhost:5000/admin')
    print('=' * 50)
    socketio.run(app, host='0.0.0.0', port=5000, debug=False, allow_unsafe_werkzeug=True)
