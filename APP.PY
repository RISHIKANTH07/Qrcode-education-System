#!/usr/bin/env python3
"""
QR Code Education System - Flask Backend (Separate Python file)
Run with: python app.py
"""

import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
import qrcode

# ========== CONFIGURATION ==========
app = Flask(__name__)
app.secret_key = 'change-this-to-a-secure-random-key'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['QR_FOLDER'] = 'static/qrcodes'
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5MB
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# Create necessary folders
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['QR_FOLDER'], exist_ok=True)

# ========== DATABASE SETUP ==========
DB_PATH = 'qr_education.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # Users table
    c.execute('''CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL,
                    role TEXT NOT NULL
                )''')
    # Products table
    c.execute('''CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    image_filename TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )''')
    # Insert default users if not exists
    admin = c.execute("SELECT * FROM users WHERE username='admin'").fetchone()
    if not admin:
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                  ('admin', generate_password_hash('admin123'), 'admin'))
    normal = c.execute("SELECT * FROM users WHERE username='user'").fetchone()
    if not normal:
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                  ('user', generate_password_hash('user123'), 'normal'))
    conn.commit()
    conn.close()

init_db()

# ========== HELPER FUNCTIONS ==========
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_qr_code(product_id, base_url):
    """Generate QR code PNG and return filename."""
    product_url = f"{base_url}/product/{product_id}"
    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(product_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    filename = f"product_{product_id}.png"
    img.save(os.path.join(app.config['QR_FOLDER'], filename))
    return filename

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('role') != 'admin':
            abort(403)
        return f(*args, **kwargs)
    return decorated

# ========== ROUTES ==========
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        user = c.execute("SELECT id, username, password, role FROM users WHERE username=?", (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user[2], password):
            session['user_id'] = user[0]
            session['username'] = user[1]
            session['role'] = user[3]
            flash(f'Welcome {user[1]}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    products = c.execute("SELECT id, title, content, image_filename, created_at FROM products ORDER BY created_at DESC").fetchall()
    conn.close()
    if session['role'] == 'admin':
        return render_template('admin.html', products=products)
    else:
        return render_template('normal.html', products=products)

@app.route('/admin/create', methods=['POST'])
@login_required
@admin_required
def create_product():
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    if not title or not content:
        flash('Title and content are required', 'danger')
        return redirect(url_for('dashboard'))
    if 'photo' not in request.files:
        flash('No file uploaded', 'danger')
        return redirect(url_for('dashboard'))
    file = request.files['photo']
    if file.filename == '' or not allowed_file(file.filename):
        flash('Invalid file type. Use PNG, JPG, JPEG, GIF.', 'danger')
        return redirect(url_for('dashboard'))
    # Save image with unique name
    ext = file.filename.rsplit('.', 1)[1].lower()
    image_filename = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))
    # Insert product
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("INSERT INTO products (title, content, image_filename, created_at) VALUES (?,?,?,?)",
              (title, content, image_filename, now))
    product_id = c.lastrowid
    conn.commit()
    conn.close()
    # Generate QR code
    base_url = request.host_url.rstrip('/')
    generate_qr_code(product_id, base_url)
    flash('Product created and QR code generated!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/admin/delete/<int:product_id>', methods=['POST'])
@login_required
@admin_required
def delete_product(product_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    product = c.execute("SELECT image_filename FROM products WHERE id=?", (product_id,)).fetchone()
    if product:
        # Delete image file
        img_path = os.path.join(app.config['UPLOAD_FOLDER'], product[0])
        if os.path.exists(img_path):
            os.remove(img_path)
        # Delete QR code file
        qr_path = os.path.join(app.config['QR_FOLDER'], f"product_{product_id}.png")
        if os.path.exists(qr_path):
            os.remove(qr_path)
        c.execute("DELETE FROM products WHERE id=?", (product_id,))
        conn.commit()
        flash('Product deleted', 'success')
    else:
        flash('Product not found', 'danger')
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/product/<int:product_id>')
def product_detail(product_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    product = c.execute("SELECT id, title, content, image_filename FROM products WHERE id=?", (product_id,)).fetchone()
    conn.close()
    if not product:
        abort(404)
    return render_template('product.html', product={
        'id': product[0],
        'title': product[1],
        'content': product[2],
        'image_filename': product[3]
    })

# Serve uploaded files (images and qrcodes)
@app.route('/static/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/static/qrcodes/<filename>')
def qr_code_file(filename):
    return send_from_directory(app.config['QR_FOLDER'], filename)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)