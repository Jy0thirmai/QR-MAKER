# app.py
from flask import Flask, request, jsonify, send_from_directory, redirect, session
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector
import os
from dotenv import load_dotenv
load_dotenv()
from flask import render_template


app = Flask(__name__, static_folder='')
CORS(app)
app.secret_key = os.getenv("SECRET_KEY")

# --- Database Configuration (change password if your MySQL root password is different) ---
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': os.getenv("DB_PASSWORD"),  
    'database': 'scancraft_db'
}

# --- Initialize DB (create database and tables if not present) ---
def init_db():
    conn = mysql.connector.connect(
        host=db_config['host'],
        user=db_config['user'],
        password=db_config['password']
    )
    c = conn.cursor()
    c.execute("CREATE DATABASE IF NOT EXISTS scancraft_db")
    conn.database = 'scancraft_db'
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        email VARCHAR(255) UNIQUE NOT NULL,
        password TEXT NOT NULL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS qr_data (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_email VARCHAR(255) NOT NULL,
        qr_type VARCHAR(50) NOT NULL,
        content TEXT NOT NULL,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.commit()
    c.close()
    conn.close()

# call DB init at startup
init_db()
from flask import render_template

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/login')
def login_page():
    return render_template('login.html')

@app.route('/register')
def register_page():
    return render_template('regiester.html')

@app.route('/history')
def history_page():
    return render_template('history.html')


# --- Serve static HTML pages (files in same folder) ---

# --- API: Register ---
@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json() or {}
    email = data.get('email', '').strip()
    password = data.get('password', '').strip()

    if not email or not password:
        return jsonify({'error': 'Email and password required'}), 400

    hashed = generate_password_hash(password)
    try:
        conn = mysql.connector.connect(**db_config)
        c = conn.cursor()
        c.execute("INSERT INTO users (email, password) VALUES (%s, %s)", (email, hashed))
        conn.commit()
        c.close()
        conn.close()
        return jsonify({"message": "Registration successful"}), 201
    except mysql.connector.errors.IntegrityError:
        return jsonify({"error": "User already exists"}), 400
    except Exception as e:
        return jsonify({"error": "DB error: " + str(e)}), 500

# --- API: Login ---
@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json() or {}
    email = data.get('email', '').strip()
    password = data.get('password', '').strip()

    if not email or not password:
        return jsonify({'error': 'Email and password required'}), 400

    try:
        conn = mysql.connector.connect(**db_config)
        c = conn.cursor()
        c.execute("SELECT password FROM users WHERE email = %s", (email,))
        row = c.fetchone()
        c.close()
        conn.close()
        if row and check_password_hash(row[0], password):
            session['user'] = email
            return jsonify({"message": "Login success"}), 200
        else:
            return jsonify({"error": "Invalid credentials"}), 401
    except Exception as e:
        return jsonify({"error": "DB error: " + str(e)}), 500

# --- Logout ---
@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.pop('user', None)
    return jsonify({"message": "Logged out"}), 200

# --- Generate QR: accepts both 'text' and 'event' types ---
@app.route('/api/generate', methods=['POST'])
def api_generate():
    data = request.get_json() or {}
    qtype = data.get('type', 'text')  # 'text' or 'event'
    user = session.get('user', 'anonymous')

    try:
        conn = mysql.connector.connect(**db_config)
        c = conn.cursor()

        if qtype == 'event':
            # expecting: title, location, start (YYYYMMDDTHHMM00), end, url (optional)
            title = data.get('title', 'Event')
            location = data.get('location', '')
            start = data.get('start', '')
            end = data.get('end', '')
            url = data.get('url', '')

            # build vCalendar VEVENT string (simple)
            vcal = f"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:{title}\nLOCATION:{location}\nDTSTART:{start}\nDTEND:{end}\n"
            if url:
                vcal += f"URL:{url}\n"
            vcal += "END:VEVENT\nEND:VCALENDAR"

            content_to_store = vcal
            display = f"Title: {title}\nLocation: {location}\nStart: {start}\nEnd: {end}\nURL: {url}"
            result = vcal

        else:
            # simple text / link QR
            text = data.get('content', '')
            content_to_store = text
            display = text
            result = text

        c.execute("INSERT INTO qr_data (user_email, qr_type, content) VALUES (%s, %s, %s)",
                  (user, qtype, content_to_store))
        conn.commit()
        c.close()
        conn.close()

        return jsonify({"result": result, "display": display}), 200

    except Exception as e:
        return jsonify({"error": "DB error: " + str(e)}), 500

# --- History: return user's QR history (requires login) ---
@app.route('/api/history', methods=['GET'])
def api_history():
    user = session.get('user')
    if not user:
        return jsonify({"error": "not_logged_in"}), 401  # empty list if not logged in

    try:
        conn = mysql.connector.connect(**db_config)
        c = conn.cursor()
        c.execute("SELECT qr_type, content, timestamp FROM qr_data WHERE user_email = %s ORDER BY timestamp DESC", (user,))
        rows = c.fetchall()
        c.close()
        conn.close()
        # return list of dictionaries
        history = [{"type": r[0], "content": r[1], "timestamp": r[2].strftime("%Y-%m-%d %H:%M:%S")} for r in rows]
        return jsonify(history)
    except Exception as e:
        return jsonify({"error": "DB error: " + str(e)}), 500

if __name__ == '__main__':
    # ensure debug while developing
    app.run(debug=True)
