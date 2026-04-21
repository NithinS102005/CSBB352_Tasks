import logging, sqlite3, base64, io, os, math
from flask import Flask, render_template
from flask_socketio import SocketIO, emit
from datetime import datetime
from PIL import Image, ImageChops

app = Flask(__name__)
app.config['SECRET_KEY'] = '!'
socketio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=50*1024*1024)

def get_db():
    conn = sqlite3.connect('chat.db')
    conn.row_factory = sqlite3.Row
    return conn

MAX_AUDIO_SIZE = 5 * 1024 * 1024  # 5 MB

def init_db():
    with get_db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, message TEXT, image BLOB, audio BLOB, audio_name TEXT, timestamp TEXT)')
        existing = [r[1] for r in conn.execute('PRAGMA table_info(messages)')]
        if 'image' not in existing:
            conn.execute('ALTER TABLE messages ADD COLUMN image BLOB')
        if 'audio' not in existing:
            conn.execute('ALTER TABLE messages ADD COLUMN audio BLOB')
        if 'audio_name' not in existing:
            conn.execute('ALTER TABLE messages ADD COLUMN audio_name TEXT')

init_db()

@app.route('/')
def index(): return render_template('index1.html')

@socketio.on('send_message')
def handle_msg(data):
    ts = datetime.now().isoformat()
    with get_db() as conn:
        conn.execute('INSERT INTO messages (username, message, timestamp) VALUES (?, ?, ?)', (data['username'], data['message'], ts))
    emit('new_message', {**data, 'timestamp': ts}, broadcast=True)

@socketio.on('send_image')
def handle_img(data):
    ts = datetime.now().isoformat()
    try:
        raw = base64.b64decode(data['image_b64'].split(',')[1] if ',' in data['image_b64'] else data['image_b64'])
        orig = Image.open(io.BytesIO(raw)).convert("RGB")

        orig_r = orig.copy(); orig_r.thumbnail((400, 400))

        img = orig.copy(); img.thumbnail((400, 400))
        buf = io.BytesIO(); img.save(buf, format="JPEG", quality=30)
        blob = buf.getvalue()

        comp = Image.open(io.BytesIO(blob)).convert("RGB")
        if orig_r.size != comp.size: orig_r = orig_r.resize(comp.size)

        pixels = list(ImageChops.difference(orig_r, comp).getdata())
        mse = round(sum(c*c for p in pixels for c in p) / (len(pixels) * 3), 2)
        psnr = round(10 * math.log10(255*255 / mse), 2) if mse > 0 else 100.0
        quality_loss_pct = round(max(0, min(100, (1 - psnr / 50) * 100)), 1)

        original_size = data.get('original_size', 0)
        compressed_size = len(blob)

        with get_db() as conn:
            conn.execute('INSERT INTO messages (username, image, timestamp) VALUES (?, ?, ?)', (data['username'], blob, ts))

        emit('new_image', {
            'username': data['username'], 'image_b64': "data:image/jpeg;base64," + base64.b64encode(blob).decode(),
            'timestamp': ts,
            'compression_pct': round((1 - compressed_size / original_size) * 100, 1) if original_size > 0 else None,
            'size_saved_kb': round((original_size - compressed_size) / 1024, 1) if original_size > 0 else None,
            'mse': mse, 'psnr': psnr, 'quality_loss_pct': quality_loss_pct
        }, broadcast=True)
    except Exception as e: print(e)

@socketio.on('send_audio')
def handle_audio(data):
    ts = datetime.now().isoformat()
    try:
        raw = base64.b64decode(data['audio_b64'].split(',')[1] if ',' in data['audio_b64'] else data['audio_b64'])
        if len(raw) > MAX_AUDIO_SIZE:
            emit('audio_error', {'error': f'File too large. Maximum allowed size is 5 MB.'})
            return
        audio_name = data.get('audio_name', 'audio')
        with get_db() as conn:
            conn.execute('INSERT INTO messages (username, audio, audio_name, timestamp) VALUES (?, ?, ?, ?)',
                         (data['username'], raw, audio_name, ts))
        emit('new_audio', {
            'username': data['username'],
            'audio_b64': 'data:audio/mpeg;base64,' + base64.b64encode(raw).decode(),
            'audio_name': audio_name,
            'timestamp': ts,
            'size_kb': round(len(raw) / 1024, 1)
        }, broadcast=True)
    except Exception as e: print(e)

@socketio.on('connect')
def connect():
    with get_db() as conn:
        rows = conn.execute('SELECT username, message, image, audio, audio_name, timestamp FROM messages ORDER BY id DESC LIMIT 50').fetchall()
    history = []
    for r in reversed(rows):
        d = {'username': r[0], 'timestamp': r[5]}
        if r[2]:   # image
            d['image_b64'] = "data:image/jpeg;base64," + base64.b64encode(r[2]).decode()
        elif r[3]: # audio
            d['audio_b64'] = 'data:audio/mpeg;base64,' + base64.b64encode(r[3]).decode()
            d['audio_name'] = r[4] or 'audio'
            d['size_kb'] = round(len(r[3]) / 1024, 1)
        else:
            d['message'] = r[1]
        history.append(d)
    emit('chat_history', history)

if __name__ == '__main__':
    print(f"\n{'='*50}\nAccess locally:  http://localhost:5000\nAccess on LAN:   http://10.10.36.142:5000\n{'='*50}\n")
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)