import base64
import io
import json
import os
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from functools import wraps
from urllib.parse import quote
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, jsonify, send_from_directory, Response
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

try:
    from PIL import Image as PILImage
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import cloudinary
    import cloudinary.uploader
    HAS_CLOUDINARY = bool(os.environ.get('CLOUDINARY_URL', '').strip() and cloudinary)
except ImportError:
    HAS_CLOUDINARY = False

try:
    import psycopg2
    import psycopg2.extras
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

app = Flask(__name__)

IS_PRODUCTION = bool(os.environ.get('RENDER') or os.environ.get('DATABASE_URL'))
_env_secret = os.environ.get('SECRET_KEY', '').strip()
if _env_secret:
    app.secret_key = _env_secret
elif IS_PRODUCTION:
    app.secret_key = secrets.token_hex(32)
else:
    app.secret_key = 'relan-mens-wear-local-dev-secret-key'

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=IS_PRODUCTION,
    MAX_CONTENT_LENGTH=25 * 1024 * 1024,
)

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
USE_POSTGRES = bool(DATABASE_URL and HAS_PSYCOPG2)

DATA_DIR = os.environ.get('DATA_DIR', '.')
DB_NAME = os.path.join(DATA_DIR, 'store.db')
app.config['UPLOAD_FOLDER'] = (
    os.path.join(DATA_DIR, 'uploads') if DATA_DIR != '.' else os.path.join('static', 'uploads')
)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

STORE_INFO = {
    'brand': 'Relan Mens Wear',
    'address': '3058 Agra Road, near 5 Kandil, Dhule, Maharashtra 424001',
    'phone': os.environ.get('STORE_PHONE', '+91 98230 00000'),
    'upi_id': os.environ.get('STORE_UPI_ID', 'relanmenswear@upi'),
    'hours': 'Mon–Sun: 10:30 AM – 9:30 PM',
    'local_pincodes': ['424001', '424002', '424003', '424004', '424005'],
    'free_shipping_threshold': 1000.0,
    'standard_shipping_fee': 80.0
}
DEFAULT_PUBLIC_BASE_URL = 'https://relanmenswear.onrender.com'
DEFAULT_FAST2SMS_ROUTE = 'q'
DEFAULT_GEMINI_MODEL = 'gemini-2.5-flash'

OTP_EXPIRY_SECONDS = 300
MAX_OTP_ATTEMPTS = 5

MAHARASHTRA_PINCODE_DIRECTORY = {
    '424001': {'state': 'Maharashtra', 'city': 'Dhule', 'areas': ['5 Kandil', 'Agra Road', 'Parola Road', 'Malegaon Road', 'Station Road', 'Subhash Chowk']},
    '424002': {'state': 'Maharashtra', 'city': 'Dhule', 'areas': ['Deopur', 'Sakri Road', 'Vidya Nagari', 'Wadibhokar Road', 'Prakash Nagar', 'Jaihind Colony']},
    '424003': {'state': 'Maharashtra', 'city': 'Dhule', 'areas': ['Chitod Road', 'Nehru Nagar', 'Industrial Estate', 'Azad Nagar']},
    '424004': {'state': 'Maharashtra', 'city': 'Dhule', 'areas': ['Mogalai', 'Bhadgaon Road', 'Station Area']},
    '424005': {'state': 'Maharashtra', 'city': 'Dhule', 'areas': ['MIDC', 'Avadhan', 'Dhule MIDC']},
    '425001': {'state': 'Maharashtra', 'city': 'Jalgaon', 'areas': ['Station Road', 'Navi Peth', 'MJ College Road', 'Subhash Chowk']},
    '425409': {'state': 'Maharashtra', 'city': 'Nandurbar', 'areas': ['Shahada Road', 'Station Road', 'Shivaji Chowk']},
    '423203': {'state': 'Maharashtra', 'city': 'Malegaon', 'areas': ['Camp Road', 'Moti Bagh', 'Soygaon', 'Old Agra Road']},
    '422001': {'state': 'Maharashtra', 'city': 'Nashik', 'areas': ['Sharanpur', 'College Road', 'CBS', 'Canada Corner', 'Dwarka']},
    '422002': {'state': 'Maharashtra', 'city': 'Nashik', 'areas': ['Nashik Road', 'Deolali Camp', 'Upnagar']},
    '422003': {'state': 'Maharashtra', 'city': 'Nashik', 'areas': ['Gangapur Road', 'Ashok Stambh', 'Tidke Colony']},
    '422007': {'state': 'Maharashtra', 'city': 'Nashik', 'areas': ['Satpur', 'MIDC Satpur', 'Trimurti Chowk']},
    '422009': {'state': 'Maharashtra', 'city': 'Nashik', 'areas': ['Indira Nagar', 'Govind Nagar', 'Pathardi Phata']},
    '411001': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Camp', 'MG Road', 'Pune Station', 'Koregaon Park', 'Bund Garden', 'Rasta Peth']},
    '411002': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Bajirao Road', 'Budhwar Peth', 'Shukrawar Peth', 'Mandai']},
    '411004': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Deccan Gymkhana', 'FC Road', 'JM Road', 'Prabhat Road', 'Law College Road']},
    '411005': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Shivajinagar', 'Model Colony', 'Apte Road']},
    '411007': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Aundh', 'Ganeshkhind', 'University Road', 'Bremen Chowk']},
    '411014': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Viman Nagar', 'Kharadi', 'Chandan Nagar', 'Wadgaon Sheri', 'Phoenix Marketcity']},
    '411018': {'state': 'Maharashtra', 'city': 'Pimpri-Chinchwad', 'areas': ['Pimpri', 'Chinchwad', 'Nehru Nagar', 'Sant Tukaram Nagar']},
    '411028': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Hadapsar', 'Magarpatta City', 'Amanora', 'Saswad Road', 'Gadital']},
    '411030': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Sadashiv Peth', 'Tilak Road', 'Navi Peth', 'Perugate']},
    '411037': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Bibwewadi', 'Market Yard', 'Swargate', 'Salisbury Park', 'Gultekdi']},
    '411038': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Kothrud', 'Paud Road', 'Karve Nagar', 'Rambaug Colony', 'MIT Road']},
    '411045': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Baner', 'Balewadi', 'Balewadi High Street', 'Sus Road']},
    '411057': {'state': 'Maharashtra', 'city': 'Pune', 'areas': ['Hinjawadi', 'Wakad', 'Phase 1', 'Phase 2', 'Phase 3', 'Marunji']},
    '400001': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Fort', 'CST', 'Ballard Estate', 'Colaba', 'Churchgate']},
    '400004': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Girgaon', 'Charni Road', 'Opera House', 'Kalbadevi']},
    '400012': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Parel', 'Lalbaug', 'Bhoiwada']},
    '400028': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Dadar West', 'Shivaji Park', 'Prabhadevi']},
    '400050': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Bandra West', 'Linking Road', 'Pali Hill', 'Carter Road']},
    '400053': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Andheri West', 'Lokhandwala', 'Versova', 'DN Nagar']},
    '400069': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Andheri East', 'MIDC', 'Marol', 'Saki Naka']},
    '400076': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Powai', 'Hiranandani Gardens', 'IIT Bombay']},
    '400086': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Ghatkopar West', 'Amrut Nagar', 'Pant Nagar']},
    '400092': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Borivali West', 'IC Colony', 'Eksar']},
    '400101': {'state': 'Maharashtra', 'city': 'Mumbai', 'areas': ['Kandivali West', 'Mahavir Nagar', 'Charkop']},
    '400601': {'state': 'Maharashtra', 'city': 'Thane', 'areas': ['Naupada', 'Station Road', 'Jambli Naka', 'Panchpakhadi']},
    '400607': {'state': 'Maharashtra', 'city': 'Thane', 'areas': ['Majiwada', 'Kapurbawdi', 'Ghodbunder Road']},
    '400703': {'state': 'Maharashtra', 'city': 'Navi Mumbai', 'areas': ['Vashi', 'Sector 17', 'Sector 30']},
    '400706': {'state': 'Maharashtra', 'city': 'Navi Mumbai', 'areas': ['Nerul', 'Seawoods', 'Dadar/Shiravane']},
    '421301': {'state': 'Maharashtra', 'city': 'Kalyan', 'areas': ['Kalyan West', 'Station Road', 'Karnik Road']},
    '421201': {'state': 'Maharashtra', 'city': 'Dombivli', 'areas': ['Dombivli East', 'Phadke Road', 'MIDC']},
    '440001': {'state': 'Maharashtra', 'city': 'Nagpur', 'areas': ['Civil Lines', 'Sadarpur', 'Variety Square', 'Shankar Nagar']},
    '440010': {'state': 'Maharashtra', 'city': 'Nagpur', 'areas': ['Ramdaspeth', 'Bajaj Nagar', 'Laxmi Nagar', 'Abhyankar Nagar']},
    '440012': {'state': 'Maharashtra', 'city': 'Nagpur', 'areas': ['Pratap Nagar', 'Subhash Nagar', 'Trimurti Nagar']},
    '440022': {'state': 'Maharashtra', 'city': 'Nagpur', 'areas': ['Manish Nagar', 'Mihan', 'Somalwada']},
    '444601': {'state': 'Maharashtra', 'city': 'Amravati', 'areas': ['Rajkamal Chowk', 'Irwin Chowk', 'Rathi Nagar']},
    '444001': {'state': 'Maharashtra', 'city': 'Akola', 'areas': ['Tower Chowk', 'Jatharpeth', 'Ratanlal Plot']},
    '442401': {'state': 'Maharashtra', 'city': 'Chandrapur', 'areas': ['Civil Lines', 'Jatpura Gate', 'Tukum']},
    '431001': {'state': 'Maharashtra', 'city': 'Chhatrapati Sambhajinagar', 'areas': ['CIDCO', 'Kranti Chowk', 'Jalna Road', 'Nirala Bazar', 'Osmanpura']},
    '431005': {'state': 'Maharashtra', 'city': 'Chhatrapati Sambhajinagar', 'areas': ['Garkheda', 'Beed Bypass', 'Satara Parisar', 'Padampura']},
    '413512': {'state': 'Maharashtra', 'city': 'Latur', 'areas': ['Ausar Road', 'Shivaji Chowk', 'Barshi Road']},
    '431601': {'state': 'Maharashtra', 'city': 'Nanded', 'areas': ['Vazirabad', 'Shivaji Nagar', 'Degloor Naka']},
    '413001': {'state': 'Maharashtra', 'city': 'Solapur', 'areas': ['Railway Lines', 'Civil Lines', 'Saat Rasta', 'Navi Peth']},
    '416001': {'state': 'Maharashtra', 'city': 'Kolhapur', 'areas': ['Rajarampuri', 'Shahupuri', 'Rankala', 'Tarabai Park']},
    '416416': {'state': 'Maharashtra', 'city': 'Sangli', 'areas': ['Vishrambag', 'Market Yard', 'Gaon Bhag']},
    '415001': {'state': 'Maharashtra', 'city': 'Satara', 'areas': ['Powai Naka', 'Rajwada', 'Satara City']},
    '414001': {'state': 'Maharashtra', 'city': 'Ahilyanagar', 'areas': ['Savedi', 'Station Road', 'Pipeline Road']},
    '415612': {'state': 'Maharashtra', 'city': 'Ratnagiri', 'areas': ['Maruti Mandir', 'Nachane Road', 'Kuwarbav']},
    '416520': {'state': 'Maharashtra', 'city': 'Malvan', 'areas': ['Bunder Road', 'Chivla', 'Tarkarli Road']}
}


def normalize_phone(raw_phone):
    digits = ''.join(ch for ch in str(raw_phone or '') if ch.isdigit())
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    return digits


def is_allowed_image(filename):
    if not filename or '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].strip().lower()
    return ext in ALLOWED_IMAGE_EXTENSIONS


def compress_image_bytes(raw_bytes, max_dim=1400, quality=82):
    """Resizes and converts large photos to WebP when Pillow is available."""
    if not HAS_PIL:
        return raw_bytes, 'image/jpeg'
    try:
        img = PILImage.open(io.BytesIO(raw_bytes))
        if img.mode in ('RGBA', 'P'):
            img = img.convert('RGB')
        img.thumbnail((max_dim, max_dim))
        out = io.BytesIO()
        img.save(out, format='WEBP', quality=quality, method=4)
        return out.getvalue(), 'image/webp'
    except Exception:
        return raw_bytes, 'image/jpeg'


def store_product_image(file_storage, sku_prefix):
    if not file_storage or not file_storage.filename:
        return None, None
    if not is_allowed_image(file_storage.filename):
        return None, 'Allowed image formats: PNG, JPG, JPEG, WEBP, GIF.'

    raw_bytes = file_storage.read()
    if not raw_bytes:
        return None, 'Uploaded file was empty.'

    compressed_bytes, mime_type = compress_image_bytes(raw_bytes)

    if HAS_CLOUDINARY:
        try:
            res = cloudinary.uploader.upload(
                io.BytesIO(compressed_bytes),
                folder='relan_mens_wear',
                public_id=f"{sku_prefix}_{secrets.token_hex(4)}",
                resource_type='image'
            )
            return res['secure_url'], None
        except Exception as exc:
            app.logger.warning("Cloudinary upload failed, falling back to DB storage: %s", exc)

    return {'bytes': compressed_bytes, 'mime': mime_type}, None


def _insert_db_product_image(db, product_id, b64_data, mime_type, order, now_str):
    if db.is_pg:
        row = db.execute(
            """INSERT INTO product_images (product_id, image_data, mime_type, sort_order, created_at)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (product_id, b64_data, mime_type, order, now_str)
        ).fetchone()
        return row['id']
    cur = db.execute(
        """INSERT INTO product_images (product_id, image_data, mime_type, sort_order, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (product_id, b64_data, mime_type, order, now_str)
    )
    return cur.lastrowid


def save_multiple_product_images(db, product_id, sku, files_list, urls_raw, replace_existing=False):
    if replace_existing:
        db.execute("DELETE FROM product_images WHERE product_id = ?", (product_id,))

    existing_count = db.execute(
        "SELECT COUNT(*) AS cnt FROM product_images WHERE product_id = ?",
        (product_id,)
    ).fetchone()['cnt']
    order = existing_count
    first_public_url = None
    warnings = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    for file_storage in files_list:
        if not file_storage or not file_storage.filename:
            continue
        stored, err = store_product_image(file_storage, sku)
        if err:
            warnings.append(err)
            continue
        if isinstance(stored, str):
            db.execute(
                "INSERT INTO product_images (product_id, image_url, sort_order, created_at) VALUES (?, ?, ?, ?)",
                (product_id, stored, order, now_str)
            )
            public_url = stored
        else:
            b64_data = base64.b64encode(stored['bytes']).decode('ascii')
            img_id = _insert_db_product_image(db, product_id, b64_data, stored['mime'], order, now_str)
            public_url = f"/product-image/{img_id}"

        if first_public_url is None:
            first_public_url = public_url
        order += 1

    for raw_line in (urls_raw or '').replace(',', '\n').splitlines():
        u = raw_line.strip()
        if not u:
            continue
        if not u.startswith(('http://', 'https://')):
            warnings.append(f"Skipped invalid URL '{u}' (must start with http:// or https://).")
            continue
        db.execute(
            "INSERT INTO product_images (product_id, image_url, sort_order, created_at) VALUES (?, ?, ?, ?)",
            (product_id, u, order, now_str)
        )
        if first_public_url is None:
            first_public_url = u
        order += 1

    if first_public_url:
        current_prod = db.execute("SELECT image FROM products WHERE id = ?", (product_id,)).fetchone()
        if replace_existing or not (current_prod and current_prod['image']):
            db.execute("UPDATE products SET image = ? WHERE id = ?", (first_public_url, product_id))

    return first_public_url, "; ".join(warnings) if warnings else None


class DBWrapper:
    """Thin adapter supporting both PostgreSQL (%s) and SQLite (?) with dict-like rows."""
    def __init__(self, conn, is_pg):
        self.conn = conn
        self.is_pg = is_pg

    def _adapt_sql(self, sql):
        return sql.replace('?', '%s') if self.is_pg else sql

    def execute(self, sql, params=()):
        adapted = self._adapt_sql(sql)
        if self.is_pg:
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(adapted, params)
            return cur
        return self.conn.execute(adapted, params)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def get_db():
    if USE_POSTGRES:
        conn = psycopg2.connect(DATABASE_URL, sslmode=os.environ.get('PGSSLMODE', 'require'))
        return DBWrapper(conn, True)
    conn = sqlite3.connect(DB_NAME, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return DBWrapper(conn, False)


def _ensure_column(db, table, col_name, col_def):
    if db.is_pg:
        db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_name} {col_def}")
    else:
        cols = [r['name'] for r in db.execute(f"PRAGMA table_info({table})").fetchall()]
        if col_name not in cols:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db():
    db = get_db()
    pk = "SERIAL PRIMARY KEY" if db.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real_t = "DOUBLE PRECISION" if db.is_pg else "REAL"

    db.execute(f'''CREATE TABLE IF NOT EXISTS users (
        id {pk},
        name TEXT NOT NULL,
        phone TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'customer',
        phone_verified INTEGER DEFAULT 0,
        saved_pincode TEXT DEFAULT '',
        saved_state TEXT DEFAULT 'Maharashtra',
        saved_city TEXT DEFAULT '',
        saved_area TEXT DEFAULT '',
        saved_street TEXT DEFAULT '',
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS otp_verifications (
        id {pk},
        phone TEXT NOT NULL,
        purpose TEXT NOT NULL DEFAULT 'login',
        code_hash TEXT NOT NULL,
        expires_at {real_t} NOT NULL,
        attempts INTEGER DEFAULT 0,
        verified INTEGER DEFAULT 0,
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS outbound_messages (
        id {pk},
        recipient_phone TEXT NOT NULL,
        channel TEXT NOT NULL DEFAULT 'sms_whatsapp',
        message_type TEXT NOT NULL DEFAULT 'order_confirmation',
        body TEXT NOT NULL,
        delivery_status TEXT NOT NULL DEFAULT 'queued',
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS products (
        id {pk},
        sku TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        price {real_t} NOT NULL,
        sizes TEXT NOT NULL,
        stock INTEGER NOT NULL,
        image TEXT,
        description TEXT,
        badge TEXT DEFAULT '',
        fabric_care TEXT DEFAULT ''
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS product_images (
        id {pk},
        product_id INTEGER NOT NULL,
        image_url TEXT DEFAULT '',
        image_data TEXT DEFAULT '',
        mime_type TEXT DEFAULT 'image/webp',
        sort_order INTEGER DEFAULT 0,
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS orders (
        id {pk},
        tracking_code TEXT DEFAULT '',
        user_id INTEGER NOT NULL,
        customer_name TEXT NOT NULL,
        phone TEXT NOT NULL,
        area TEXT NOT NULL,
        city TEXT NOT NULL,
        state TEXT NOT NULL,
        street_address TEXT NOT NULL,
        pincode TEXT NOT NULL,
        items_summary TEXT NOT NULL,
        coupon_code TEXT DEFAULT '',
        discount_amount {real_t} DEFAULT 0.0,
        total_amount {real_t} NOT NULL,
        shipping_fee {real_t} NOT NULL,
        payment_method TEXT DEFAULT 'Cash on Delivery',
        payment_ref TEXT DEFAULT '',
        exchange_note TEXT DEFAULT '',
        status TEXT DEFAULT 'Confirmed',
        order_date TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS coupons (
        id {pk},
        code TEXT UNIQUE NOT NULL,
        discount_type TEXT NOT NULL DEFAULT 'percent',
        discount_value {real_t} NOT NULL,
        min_order {real_t} NOT NULL DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS support_tickets (
        id {pk},
        name TEXT NOT NULL,
        phone TEXT NOT NULL,
        topic TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS promo_banners (
        id {pk},
        tag TEXT NOT NULL,
        title TEXT NOT NULL,
        subtitle TEXT NOT NULL,
        cta_text TEXT DEFAULT 'Shop Collection',
        cta_category TEXT DEFAULT '',
        theme TEXT DEFAULT 'amber',
        is_active INTEGER DEFAULT 1,
        created_at TEXT
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS wishlist (
        id {pk},
        user_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        created_at TEXT,
        UNIQUE(user_id, product_id)
    )''')

    db.execute(f'''CREATE TABLE IF NOT EXISTS reviews (
        id {pk},
        product_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        user_name TEXT NOT NULL,
        rating INTEGER NOT NULL,
        comment TEXT NOT NULL,
        created_at TEXT
    )''')

    _ensure_column(db, 'users', 'phone_verified', 'INTEGER DEFAULT 0')
    _ensure_column(db, 'orders', 'tracking_code', "TEXT DEFAULT ''")

    legacy_orders = db.execute("SELECT id FROM orders WHERE tracking_code IS NULL OR tracking_code = ''").fetchall()
    for row in legacy_orders:
        code = f"RLN-{row['id']:05d}-{secrets.token_hex(2).upper()}"
        db.execute("UPDATE orders SET tracking_code = ? WHERE id = ?", (code, row['id']))

    admin_name = os.environ.get('ADMIN_NAME', 'Main Owner').strip() or 'Main Owner'
    admin_phone = normalize_phone(os.environ.get('ADMIN_PHONE', '9999999999')) or '9999999999'
    env_admin_password = os.environ.get('ADMIN_PASSWORD', '').strip()

    existing_admin = db.execute("SELECT id, password FROM users WHERE role = 'super_admin' ORDER BY id ASC LIMIT 1").fetchone()
    if not existing_admin:
        initial_pw = env_admin_password or secrets.token_urlsafe(12)
        db.execute(
            "INSERT INTO users (name, phone, password, role, phone_verified, created_at) VALUES (?, ?, ?, 'super_admin', 1, ?)",
            (admin_name, admin_phone, generate_password_hash(initial_pw), datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        if not env_admin_password:
            app.logger.warning(
                "No ADMIN_PASSWORD env var set; generated a one-time super_admin password for %s: %s",
                admin_phone, initial_pw
            )
    elif env_admin_password and not check_password_hash(existing_admin['password'], env_admin_password):
        db.execute(
            "UPDATE users SET name = ?, phone = ?, password = ? WHERE id = ?",
            (admin_name, admin_phone, generate_password_hash(env_admin_password), existing_admin['id'])
        )

    cnt_coupons = db.execute("SELECT COUNT(*) AS cnt FROM coupons").fetchone()['cnt']
    if cnt_coupons == 0:
        for row in [
            ('FESTIVE10', 'percent', 10.0, 999.0, datetime.now().strftime("%Y-%m-%d %H:%M")),
            ('DHULE100', 'flat', 100.0, 799.0, datetime.now().strftime("%Y-%m-%d %H:%M"))
        ]:
            db.execute(
                "INSERT INTO coupons (code, discount_type, discount_value, min_order, is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                row
            )

    cnt_banners = db.execute("SELECT COUNT(*) AS cnt FROM promo_banners").fetchone()['cnt']
    if cnt_banners == 0:
        for row in [
            ('FESTIVE OFFER • USE CODE FESTIVE10', 'Wedding & Festive Indo-Western Showcase — Extra 10% Off', 'Explore Jodhpuri suits, embroidered kurtas & ceremonial wear at 3058 Agra Road, near 5 Kandil.', 'Shop Ethnic Wear', 'Ethnic Wear', 'amber', datetime.now().strftime("%Y-%m-%d %H:%M")),
            ('BIG SIZE SPECIAL • USE CODE DHULE100', 'True Comfort Fit: 3XL–5XL Shirts & Jeans Up to 50 Waist', 'Free delivery across Dhule (424001–424005) & Pan-India orders above ₹1,000.', 'Browse Big Sizes', 'Big Size (3XL-5XL)', 'emerald', datetime.now().strftime("%Y-%m-%d %H:%M"))
        ]:
            db.execute(
                "INSERT INTO promo_banners (tag, title, subtitle, cta_text, cta_category, theme, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                row
            )

    db.commit()
    db.close()


init_db()


def dispatch_outbound_message(db, phone, message_text, message_type='order_confirmation'):
    clean_phone = normalize_phone(phone)
    e164_phone = f"+91{clean_phone}" if len(clean_phone) == 10 else f"+{clean_phone}"
    status = 'logged'

    fast2sms_key = os.environ.get('FAST2SMS_API_KEY', '').strip()
    fast2sms_route = (os.environ.get('FAST2SMS_ROUTE') or DEFAULT_FAST2SMS_ROUTE).strip()
    webhook_url = os.environ.get('MESSAGING_WEBHOOK_URL', '').strip()
    twilio_sid = os.environ.get('TWILIO_ACCOUNT_SID', '').strip()
    twilio_token = os.environ.get('TWILIO_AUTH_TOKEN', '').strip()
    twilio_from = os.environ.get('TWILIO_FROM_NUMBER', '').strip()

    try:
        if fast2sms_key and len(clean_phone) == 10:
            payload = json.dumps({
                'route': fast2sms_route,
                'message': message_text,
                'language': 'english',
                'flash': 0,
                'numbers': clean_phone
            }).encode('utf-8')
            req = urllib.request.Request(
                'https://www.fast2sms.com/dev/bulkV2',
                data=payload,
                headers={
                    'authorization': fast2sms_key,
                    'Content-Type': 'application/json'
                },
                method='POST'
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp_data = json.loads(resp.read().decode('utf-8'))
                status = 'sent_fast2sms' if resp_data.get('return') else 'failed_fast2sms'
        elif webhook_url:
            payload = json.dumps({
                'to': e164_phone,
                'phone': clean_phone,
                'type': message_type,
                'message': message_text,
                'store': STORE_INFO['brand']
            }).encode('utf-8')
            req = urllib.request.Request(
                webhook_url,
                data=payload,
                headers={'Content-Type': 'application/json'},
                method='POST'
            )
            with urllib.request.urlopen(req, timeout=5):
                status = 'sent_webhook'
        elif twilio_sid and twilio_token and twilio_from:
            api_url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            form_data = urllib.parse.urlencode({
                'To': e164_phone,
                'From': twilio_from,
                'Body': message_text
            }).encode('utf-8')
            auth_token = base64.b64encode(f"{twilio_sid}:{twilio_token}".encode('utf-8')).decode('ascii')
            req = urllib.request.Request(
                api_url,
                data=form_data,
                headers={
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'Authorization': f'Basic {auth_token}'
                },
                method='POST'
            )
            with urllib.request.urlopen(req, timeout=6):
                status = 'sent_sms'
    except (urllib.error.URLError, TimeoutError, Exception) as exc:
        app.logger.warning("Outbound message gateway notice (%s): %s", message_type, exc)
        status = 'queued_fallback'

    db.execute(
        """INSERT INTO outbound_messages (recipient_phone, channel, message_type, body, delivery_status, created_at)
           VALUES (?, 'sms_whatsapp', ?, ?, ?, ?)""",
        (clean_phone, message_type, message_text, status, datetime.now().strftime("%Y-%m-%d %H:%M"))
    )
    return status


def build_order_tracking_url(tracking_code):
    base_url = (os.environ.get('PUBLIC_BASE_URL') or DEFAULT_PUBLIC_BASE_URL).strip().rstrip('/')
    path = url_for('track_order_by_code', tracking_code=tracking_code)
    if base_url and 'your-service-name.onrender.com' not in base_url:
        return f"{base_url}{path}"
    return url_for('track_order_by_code', tracking_code=tracking_code, _external=True)


def create_and_send_otp(phone, purpose='login'):
    clean_phone = normalize_phone(phone)
    if len(clean_phone) < 10:
        return False, 'Enter a valid 10-digit mobile number.', None

    otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
    expires_at = time.time() + OTP_EXPIRY_SECONDS
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    session['login_otp'] = {
        'phone': clean_phone,
        'purpose': purpose,
        'code_hash': generate_password_hash(otp_code),
        'expires_at': expires_at,
        'attempts': 0
    }

    db = get_db()
    try:
        db.execute(
            """INSERT INTO otp_verifications (phone, purpose, code_hash, expires_at, attempts, verified, created_at)
               VALUES (?, ?, ?, ?, 0, 0, ?)""",
            (clean_phone, purpose, generate_password_hash(otp_code), expires_at, now_str)
        )
        msg_body = (
            f"{STORE_INFO['brand']} verification OTP: {otp_code}. "
            f"Valid for 5 minutes. Do not share this code with anyone."
        )
        dispatch_outbound_message(db, clean_phone, msg_body, message_type=f'otp_{purpose}')
        db.commit()
    finally:
        db.close()

    return True, f'OTP sent to {clean_phone}.', otp_code if app.debug else None


def verify_otp_code(phone, entered_otp, purpose='login'):
    clean_phone = normalize_phone(phone)
    code_str = (entered_otp or '').strip()
    if len(clean_phone) < 10 or not code_str:
        return False, 'Enter your mobile number and the 6-digit OTP.'

    now_ts = time.time()
    db = get_db()
    try:
        row = db.execute(
            """SELECT * FROM otp_verifications
               WHERE phone = ? AND purpose = ? AND verified = 0
               ORDER BY id DESC LIMIT 1""",
            (clean_phone, purpose)
        ).fetchone()

        if row:
            if now_ts > float(row['expires_at'] or 0):
                return False, 'OTP has expired. Please request a new OTP.'
            attempts = int(row['attempts'] or 0)
            if attempts >= MAX_OTP_ATTEMPTS:
                return False, 'Too many incorrect OTP attempts. Please request a new OTP.'
            if not check_password_hash(row['code_hash'], code_str):
                db.execute("UPDATE otp_verifications SET attempts = ? WHERE id = ?", (attempts + 1, row['id']))
                db.commit()
                return False, 'Invalid OTP. Please try again.'
            db.execute("UPDATE otp_verifications SET verified = 1 WHERE id = ?", (row['id'],))
            db.execute("UPDATE users SET phone_verified = 1 WHERE phone = ?", (clean_phone,))
            db.commit()
            session.pop('login_otp', None)
            return True, 'OTP verified successfully!'

        record = session.get('login_otp')
        if not record or record.get('phone') != clean_phone or record.get('purpose', 'login') != purpose:
            return False, 'Please request a fresh OTP for this phone number first.'
        if now_ts > record.get('expires_at', 0):
            session.pop('login_otp', None)
            return False, 'OTP has expired. Request a new one.'
        if record.get('attempts', 0) >= MAX_OTP_ATTEMPTS:
            session.pop('login_otp', None)
            return False, 'Too many incorrect OTP attempts. Request a new OTP.'
        if not check_password_hash(record.get('code_hash', ''), code_str):
            record['attempts'] = record.get('attempts', 0) + 1
            session['login_otp'] = record
            return False, 'Invalid OTP. Please try again.'
        session.pop('login_otp', None)
        db.execute("UPDATE users SET phone_verified = 1 WHERE phone = ?", (clean_phone,))
        db.commit()
        return True, 'OTP verified successfully!'
    finally:
        db.close()


@app.errorhandler(413)
def request_entity_too_large(_err):
    flash('Total upload size exceeded 25 MB. Please select fewer photos at once or smaller files.', 'danger')
    return redirect(request.referrer or url_for('admin_dashboard'))


def resolve_pincode_location(pincode):
    pin = (pincode or '').strip()
    if len(pin) != 6 or not pin.isdigit():
        return None
    exact = MAHARASHTRA_PINCODE_DIRECTORY.get(pin)
    if exact:
        return {'state': exact['state'], 'city': exact['city'], 'areas': exact['areas'], 'exact_match': True}
    prefix2, prefix3 = pin[:2], pin[:3]
    if prefix2 in ('40', '41', '42', '43', '44'):
        inferred_city = 'Maharashtra Region'
        if prefix2 == '40':
            inferred_city = 'Mumbai / Konkan Region'
        elif prefix3 in ('411', '412'):
            inferred_city = 'Pune Region'
        elif prefix3 in ('413', '415', '416'):
            inferred_city = 'Western Maharashtra'
        elif prefix3 == '414':
            inferred_city = 'Ahilyanagar'
        elif prefix3 == '422':
            inferred_city = 'Nashik'
        elif prefix3 == '424':
            inferred_city = 'Dhule'
        elif prefix3 == '425':
            inferred_city = 'Jalgaon'
        elif prefix3 == '431':
            inferred_city = 'Chhatrapati Sambhajinagar'
        elif prefix2 == '44':
            inferred_city = 'Vidarbha / Nagpur Region'
        return {'state': 'Maharashtra', 'city': inferred_city, 'areas': [], 'exact_match': False}
    return None


def verify_full_address(pincode, state, city, area):
    pin = (pincode or '').strip()
    st = (state or '').strip()
    ct = (city or '').strip()
    ar = (area or '').strip()

    if len(pin) != 6 or not pin.isdigit():
        return False, 'Please enter a valid 6-digit PIN code (e.g., 424001 for Dhule).', None, ['424001', '411001', '400001'], False

    loc = resolve_pincode_location(pin)
    if not loc:
        return False, f"PIN {pin} is outside our Maharashtra coverage (PINs starting with 40–44). Try 424001 (Dhule).", None, ['424001'], False

    zone = 'local' if pin in STORE_INFO['local_pincodes'] else 'national'
    delivery_note = "FREE local delivery!" if zone == 'local' else "Delivery available."

    if loc['exact_match']:
        resolved_city = ct.title() if ct and ct.lower() != loc['city'].lower() else loc['city']
        known_areas = loc['areas']
        if not ar:
            suggested_default = known_areas[0] if known_areas else resolved_city
            msg = (
                f"Suggestion for {loc['city']} ({pin}): Select or enter a locality such as "
                f"{', '.join(known_areas[:4])}. Using '{suggested_default}' as a starting suggestion — {delivery_note}"
            )
            return True, msg, zone, known_areas, True

        matched_area = next(
            (a for a in known_areas if ar.lower() in a.lower() or a.lower() in ar.lower()),
            None
        )
        if matched_area:
            msg = f"Verified: {matched_area}, {loc['city']}, Maharashtra ({pin}) — {delivery_note}"
            return True, msg, zone, known_areas, False

        msg = (
            f"Locality '{ar}' isn't listed under {loc['city']} ({pin}) yet. "
            f"Suggested areas: {', '.join(known_areas[:4])}. Proceeding with '{ar.title()}' — {delivery_note}"
        )
        return True, msg, zone, known_areas, True

    resolved_city = ct.title() if len(ct) >= 2 else loc['city']
    resolved_area = ar.title() if len(ar) >= 2 else 'Main Market / Central Area'
    suggestion_only = not (len(ct) >= 2 and len(ar) >= 2)
    msg = (
        f"Suggested location for PIN {pin}: {resolved_area}, {resolved_city}, Maharashtra — {delivery_note} "
        f"(You can refine City and Locality/Area anytime.)"
        if suggestion_only
        else f"Verified: {resolved_area}, {resolved_city}, Maharashtra ({pin}) — {delivery_note}"
    )
    return True, msg, zone, [resolved_area, 'Station Road', 'Market Area'], suggestion_only


@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'service': STORE_INFO['brand']}), 200


@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    safe = secure_filename(filename)
    if not safe:
        return 'Not found', 404
    return send_from_directory(app.config['UPLOAD_FOLDER'], safe)


@app.route('/product-image/<int:image_id>')
def serve_product_image(image_id):
    db = get_db()
    try:
        row = db.execute(
            "SELECT image_data, mime_type FROM product_images WHERE id = ?",
            (image_id,)
        ).fetchone()
    finally:
        db.close()

    if not row or not row['image_data']:
        return 'Image not found', 404

    binary = base64.b64decode(row['image_data'])
    resp = Response(binary, mimetype=row['mime_type'] or 'image/webp')
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@app.context_processor
def inject_globals():
    wishlist_count = 0
    if 'user_id' in session:
        db = get_db()
        try:
            row = db.execute("SELECT COUNT(*) AS cnt FROM wishlist WHERE user_id = ?", (session['user_id'],)).fetchone()
            wishlist_count = row['cnt'] if row else 0
        finally:
            db.close()
    return {'store': STORE_INFO, 'wishlist_count': wishlist_count}


@app.template_filter('product_image_url')
def product_image_url_filter(image_val):
    val = (image_val or '').strip()
    if not val:
        return ''
    if val.startswith(('http://', 'https://', 'data:image/', '/product-image/')):
        return val
    return url_for('uploaded_file', filename=val)


@app.template_filter('order_track_url')
def order_track_url_filter(order):
    code = (order['tracking_code'] if 'tracking_code' in order.keys() and order['tracking_code'] else f"ORD-{order['id']}")
    return url_for('track_order_by_code', tracking_code=code, _external=True)


@app.template_filter('whatsapp_link')
def whatsapp_link_filter(order):
    clean_phone = normalize_phone(order['phone'])
    if len(clean_phone) == 10:
        clean_phone = '91' + clean_phone
    track_link = order_track_url_filter(order)
    text = (
        f"Hello {order['customer_name']}, update from {STORE_INFO['brand']} "
        f"(3058 Agra Road, near 5 Kandil, Dhule): Your Order #{order['id']} "
        f"({order['items_summary']}) worth Rs.{order['total_amount']:.2f} is now *{order['status']}*. "
        f"Track live status: {track_link}"
    )
    return f"https://wa.me/{clean_phone}?text={quote(text)}"


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('auth'))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('role') not in ('super_admin', 'staff_admin'):
            flash('Unauthorized access. Admin privileges required.', 'danger')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated


def super_admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('role') != 'super_admin':
            flash('Only the Main Admin can manage admin credentials.', 'danger')
            return redirect(url_for('admin_dashboard'))
        return f(*args, **kwargs)
    return decorated


def save_multiple_product_images(db, product_id, sku, files_list, urls_raw, replace_existing=False):
    if replace_existing:
        db.execute("DELETE FROM product_images WHERE product_id = ?", (product_id,))

    existing_count = db.execute(
        "SELECT COUNT(*) AS cnt FROM product_images WHERE product_id = ?",
        (product_id,)
    ).fetchone()['cnt']
    order = existing_count
    first_public_url = None
    warnings = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    for file_storage in files_list:
        if not file_storage or not file_storage.filename:
            continue
        stored, err = store_product_image(file_storage, sku)
        if err:
            warnings.append(err)
            continue
        if isinstance(stored, str):
            db.execute(
                "INSERT INTO product_images (product_id, image_url, sort_order, created_at) VALUES (?, ?, ?, ?)",
                (product_id, stored, order, now_str)
            )
            public_url = stored
        else:
            b64_data = base64.b64encode(stored['bytes']).decode('ascii')
            img_id = _insert_db_product_image(db, product_id, b64_data, stored['mime'], order, now_str)
            public_url = f"/product-image/{img_id}"

        if first_public_url is None:
            first_public_url = public_url
        order += 1

    for raw_line in (urls_raw or '').replace(',', '\n').splitlines():
        u = raw_line.strip()
        if not u:
            continue
        if not u.startswith(('http://', 'https://')):
            warnings.append(f"Skipped invalid URL '{u}' (must start with http:// or https://).")
            continue
        db.execute(
            "INSERT INTO product_images (product_id, image_url, sort_order, created_at) VALUES (?, ?, ?, ?)",
            (product_id, u, order, now_str)
        )
        if first_public_url is None:
            first_public_url = u
        order += 1

    if first_public_url:
        current_prod = db.execute("SELECT image FROM products WHERE id = ?", (product_id,)).fetchone()
        if replace_existing or not (current_prod and current_prod['image']):
            db.execute("UPDATE products SET image = ? WHERE id = ?", (first_public_url, product_id))

    return first_public_url, "; ".join(warnings) if warnings else None


@app.route('/')
def index():
    db = get_db()
    try:
        category = request.args.get('category', '')
        size_filter = request.args.get('size', '').strip().upper()
        sort_by = request.args.get('sort', 'newest')
        search = request.args.get('q', '')

        query = """
            SELECT p.*,
                   COALESCE(ROUND(AVG(r.rating)::numeric, 1), 0) AS avg_rating,
                   COUNT(r.id) AS review_count
            FROM products p
            LEFT JOIN reviews r ON p.id = r.product_id
            WHERE 1=1
        """ if db.is_pg else """
            SELECT p.*,
                   COALESCE(ROUND(AVG(r.rating), 1), 0) AS avg_rating,
                   COUNT(r.id) AS review_count
            FROM products p
            LEFT JOIN reviews r ON p.id = r.product_id
            WHERE 1=1
        """
        params = []
        if category:
            query += " AND p.category = ?"
            params.append(category)
        if size_filter:
            query += " AND (',' || UPPER(REPLACE(p.sizes, ' ', '')) || ',') LIKE ?"
            params.append(f'%,{size_filter},%')
        if search:
            query += " AND (p.name LIKE ? OR p.sku LIKE ? OR p.category LIKE ?)"
            params.extend([f'%{search}%', f'%{search}%', f'%{search}%'])

        group_cols = (
            "p.id, p.sku, p.name, p.category, p.price, p.sizes, p.stock, p.image, p.description, p.badge, p.fabric_care"
            if db.is_pg else "p.id"
        )
        query += f" GROUP BY {group_cols} "
        if sort_by == 'price_asc':
            query += "ORDER BY p.price ASC"
        elif sort_by == 'price_desc':
            query += "ORDER BY p.price DESC"
        elif sort_by == 'rating':
            query += "ORDER BY avg_rating DESC, review_count DESC"
        else:
            query += "ORDER BY p.id DESC"

        products = db.execute(query, params).fetchall()
        categories = [row['category'] for row in db.execute("SELECT DISTINCT category FROM products").fetchall()]
        banners = db.execute("SELECT * FROM promo_banners WHERE is_active = 1 ORDER BY id DESC").fetchall()
        coupons = db.execute("SELECT * FROM coupons WHERE is_active = 1 ORDER BY id DESC").fetchall()

        wishlisted_ids = set()
        if 'user_id' in session:
            rows = db.execute("SELECT product_id FROM wishlist WHERE user_id = ?", (session['user_id'],)).fetchall()
            wishlisted_ids = {r['product_id'] for r in rows}

        return render_template(
            'index.html',
            products=products,
            categories=categories,
            selected_cat=category,
            selected_size=size_filter,
            sort_by=sort_by,
            banners=banners,
            coupons=coupons,
            wishlisted_ids=wishlisted_ids
        )
    finally:
        db.close()


@app.route('/product/<int:product_id>')
def product_detail(product_id):
    db = get_db()
    try:
        product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not product:
            flash('Product not found.', 'danger')
            return redirect(url_for('index'))

        gallery_rows = db.execute(
            "SELECT id, image_url, image_data FROM product_images WHERE product_id = ? ORDER BY sort_order ASC, id ASC",
            (product_id,)
        ).fetchall()
        gallery_urls = [
            (r['image_url'] if r['image_url'] else f"/product-image/{r['id']}")
            for r in gallery_rows
        ]
        if not gallery_urls and product['image']:
            gallery_urls = [product_image_url_filter(product['image'])]

        reviews = db.execute("SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC", (product_id,)).fetchall()
        avg_rating = round(sum(r['rating'] for r in reviews) / len(reviews), 1) if reviews else 0
        in_wishlist = False
        if 'user_id' in session:
            in_wishlist = bool(db.execute(
                "SELECT id FROM wishlist WHERE user_id = ? AND product_id = ?",
                (session['user_id'], product_id)
            ).fetchone())
        return render_template(
            'product_detail.html',
            product=product,
            gallery_urls=gallery_urls,
            reviews=reviews,
            avg_rating=avg_rating,
            in_wishlist=in_wishlist
        )
    finally:
        db.close()


@app.route('/product/<int:product_id>/review', methods=['POST'])
@login_required
def add_review(product_id):
    try:
        rating = int(request.form.get('rating') or 5)
    except ValueError:
        rating = 0
    comment = (request.form.get('comment') or '').strip()
    if rating < 1 or rating > 5 or not comment:
        flash('Please provide both a 1–5 star rating and a review comment.', 'danger')
        return redirect(url_for('product_detail', product_id=product_id))
    db = get_db()
    try:
        db.execute(
            "INSERT INTO reviews (product_id, user_id, user_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (product_id, session['user_id'], session.get('user_name', 'Customer'), rating, comment, datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        db.commit()
        flash('Thank you! Your rating and review have been posted.', 'success')
    finally:
        db.close()
    return redirect(url_for('product_detail', product_id=product_id))


@app.route('/wishlist')
@login_required
def view_wishlist():
    db = get_db()
    try:
        items = db.execute('''
            SELECT p.* FROM products p
            JOIN wishlist w ON p.id = w.product_id
            WHERE w.user_id = ?
            ORDER BY w.id DESC
        ''', (session['user_id'],)).fetchall()
        return render_template('wishlist.html', items=items)
    finally:
        db.close()


@app.route('/wishlist/toggle/<int:product_id>', methods=['POST'])
@login_required
def toggle_wishlist(product_id):
    db = get_db()
    try:
        existing = db.execute("SELECT id FROM wishlist WHERE user_id = ? AND product_id = ?", (session['user_id'], product_id)).fetchone()
        if existing:
            db.execute("DELETE FROM wishlist WHERE id = ?", (existing['id'],))
            flash('Removed from your wishlist.', 'info')
        else:
            db.execute(
                "INSERT INTO wishlist (user_id, product_id, created_at) VALUES (?, ?, ?)",
                (session['user_id'], product_id, datetime.now().strftime("%Y-%m-%d %H:%M"))
            )
            flash('Saved to your wishlist!', 'success')
        db.commit()
    finally:
        db.close()
    return redirect(request.referrer or url_for('index'))


@app.route('/pincode-info/<pincode>')
def pincode_info(pincode):
    loc = resolve_pincode_location(pincode)
    if loc:
        return jsonify({'found': True, 'state': loc['state'], 'city': loc['city'], 'areas': loc['areas'], 'exact_match': loc['exact_match']})
    return jsonify({'found': False, 'suggestions': ['424001'], 'areas': []})


@app.route('/verify-address', methods=['POST'])
def verify_address():
    data = request.get_json() or {}
    ok, msg, zone, suggestions, suggestion_only = verify_full_address(
        data.get('pincode', ''), data.get('state', ''), data.get('city', ''), data.get('area', '')
    )
    return jsonify({
        'valid': ok,
        'message': msg,
        'zone': zone,
        'suggestions': suggestions,
        'areas': suggestions,
        'suggestion_only': suggestion_only
    })


@app.route('/support', methods=['GET', 'POST'])
def support():
    if request.method == 'POST':
        name = (request.form.get('name') or '').strip()
        phone = normalize_phone(request.form.get('phone'))
        topic = (request.form.get('topic') or 'General Inquiry').strip()
        message = (request.form.get('message') or '').strip()
        if name and phone and message:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO support_tickets (name, phone, topic, message, created_at) VALUES (?, ?, ?, ?, ?)",
                    (name, phone, topic, message, datetime.now().strftime("%Y-%m-%d %H:%M"))
                )
                db.commit()
                flash('Your support request has been logged. Our store team will contact you shortly.', 'success')
                return redirect(url_for('support'))
            finally:
                db.close()
        flash('Please fill in your name, phone number, and message.', 'danger')
    return render_template('support.html')


@app.route('/policies')
def policies():
    return render_template('policies.html')


@app.route('/send-login-otp', methods=['POST'])
def send_login_otp():
    data = request.get_json() or request.form or {}
    phone = normalize_phone(data.get('phone'))
    purpose = (data.get('purpose') or 'login').strip()
    if purpose == 'reset_password':
        db = get_db()
        try:
            exists = db.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
        finally:
            db.close()
        if not exists:
            return jsonify({'ok': False, 'message': 'No account is registered with that mobile number.'}), 404
    ok, msg, dev_otp = create_and_send_otp(phone, purpose=purpose)
    if not ok:
        return jsonify({'ok': False, 'message': msg}), 400
    return jsonify({'ok': True, 'message': msg, 'dev_otp': dev_otp})


@app.route('/verify-login-otp', methods=['POST'])
def verify_login_otp():
    phone = normalize_phone(request.form.get('phone'))
    entered_otp = (request.form.get('otp') or '').strip()
    ok, msg = verify_otp_code(phone, entered_otp, purpose='login')
    if not ok:
        flash(msg, 'danger')
        return redirect(url_for('auth'))

    db = get_db()
    try:
        user = db.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        if not user:
            db.execute(
                "INSERT INTO users (name, phone, password, role, phone_verified, created_at) VALUES (?, ?, ?, 'customer', 1, ?)",
                (f"Customer {phone[-4:]}", phone, generate_password_hash(secrets.token_hex(16)), datetime.now().strftime("%Y-%m-%d %H:%M"))
            )
            db.commit()
            user = db.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    finally:
        db.close()

    session['user_id'] = user['id']
    session['user_name'] = user['name']
    session['role'] = user['role']
    flash(f"OTP verified! Logged in as {user['name']}.", 'success')
    return redirect(url_for('admin_dashboard') if user['role'] in ('super_admin', 'staff_admin') else url_for('index'))


@app.route('/verify-phone-otp', methods=['POST'])
def verify_phone_otp_endpoint():
    data = request.get_json() or request.form or {}
    phone = normalize_phone(data.get('phone'))
    entered_otp = (data.get('otp') or '').strip()
    ok, msg = verify_otp_code(phone, entered_otp, purpose='phone_verify')
    status_code = 200 if ok else 400
    if request.is_json:
        return jsonify({'ok': ok, 'message': msg}), status_code
    flash(msg, 'success' if ok else 'danger')
    return redirect(request.referrer or url_for('view_cart'))


@app.route('/auth', methods=['GET', 'POST'])
def auth():
    if request.method == 'POST':
        action = request.form.get('action')
        phone = normalize_phone(request.form.get('phone'))
        password = request.form.get('password') or ''
        db = get_db()
        try:
            if action == 'register':
                name = (request.form.get('name') or '').strip()
                if not name:
                    flash('Please enter your full name.', 'danger')
                elif db.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone():
                    flash('Phone number already registered. Please log in.', 'danger')
                elif len(phone) < 10:
                    flash('Please enter a valid 10-digit mobile number.', 'danger')
                elif len(password) < 6:
                    flash('Password must be at least 6 characters.', 'danger')
                else:
                    db.execute(
                        "INSERT INTO users (name, phone, password, role, phone_verified, created_at) VALUES (?, ?, ?, 'customer', 0, ?)",
                        (name, phone, generate_password_hash(password), datetime.now().strftime("%Y-%m-%d %H:%M"))
                    )
                    db.commit()
                    flash('Account created! Please log in.', 'success')
            elif action == 'login':
                user = db.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
                if user and check_password_hash(user['password'], password):
                    session['user_id'] = user['id']
                    session['user_name'] = user['name']
                    session['role'] = user['role']
                    return redirect(url_for('admin_dashboard') if user['role'] in ('super_admin', 'staff_admin') else url_for('index'))
                flash('Invalid phone/login ID or password.', 'danger')
            elif action == 'forgot_password':
                new_password = request.form.get('new_password') or ''
                confirm_password = request.form.get('confirm_password') or ''
                otp_code = (request.form.get('otp') or '').strip()
                user = db.execute("SELECT id, name FROM users WHERE phone = ?", (phone,)).fetchone()
                if not user:
                    flash('No account found with that registered phone number.', 'danger')
                elif len(otp_code) != 6 or not otp_code.isdigit():
                    flash('Please request and enter the 6-digit OTP sent to your registered mobile number.', 'danger')
                elif len(new_password) < 6:
                    flash('New password must be at least 6 characters.', 'danger')
                elif new_password != confirm_password:
                    flash('New password and confirmation do not match.', 'danger')
                else:
                    ok_otp, otp_msg = verify_otp_code(phone, otp_code, purpose='reset_password')
                    if not ok_otp:
                        flash(otp_msg, 'danger')
                        return render_template('auth.html')
                    db.execute(
                        "UPDATE users SET password = ?, phone_verified = 1 WHERE id = ?",
                        (generate_password_hash(new_password), user['id'])
                    )
                    db.commit()
                    flash(f"OTP verified! Password updated for {user['name']} ({phone}). You can now sign in.", 'success')
        finally:
            db.close()
    return render_template('auth.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))


def calculate_coupon_discount(db, code, subtotal):
    if not code:
        return '', 0.0, None
    coupon = db.execute("SELECT * FROM coupons WHERE UPPER(code) = ? AND is_active = 1", (code.upper(),)).fetchone()
    if not coupon:
        return '', 0.0, 'Invalid or inactive coupon code.'
    if subtotal < coupon['min_order']:
        return '', 0.0, f"Coupon {coupon['code']} requires a minimum subtotal of ₹{coupon['min_order']:.0f}."
    discount = round(subtotal * (coupon['discount_value'] / 100.0), 2) if coupon['discount_type'] == 'percent' else min(subtotal, float(coupon['discount_value']))
    return coupon['code'], discount, None


@app.route('/add-to-cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    size = (request.form.get('size') or 'M').strip().upper()
    try:
        qty = int(request.form.get('qty') or 1)
    except ValueError:
        qty = 1
    if qty < 1:
        flash('Quantity must be at least 1.', 'warning')
        return redirect(request.referrer or url_for('index'))

    db = get_db()
    try:
        product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    finally:
        db.close()

    if not product or product['stock'] < qty:
        flash('Requested quantity exceeds available stock.', 'danger')
        return redirect(request.referrer or url_for('index'))

    cart = session.get('cart') or {}
    cart_key = f"{product_id}_{size}"
    current_qty = (cart.get(cart_key) or {}).get('qty', 0)
    if current_qty + qty > product['stock']:
        flash(f"Only {product['stock']} units available in stock.", 'warning')
        return redirect(request.referrer or url_for('index'))

    cart[cart_key] = {
        'product_id': product['id'],
        'sku': product['sku'],
        'name': product['name'],
        'size': size,
        'price': float(product['price']),
        'qty': current_qty + qty
    }
    session['cart'] = cart
    flash(f"Added {product['name']} (Size: {size}) to cart.", 'success')
    return redirect(request.referrer or url_for('index'))


@app.route('/cart')
def view_cart():
    cart = session.get('cart') or {}
    subtotal = sum(float(item['price']) * int(item['qty']) for item in cart.values())
    db = get_db()
    try:
        coupons = db.execute("SELECT * FROM coupons WHERE is_active = 1").fetchall()
        saved_user = db.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone() if 'user_id' in session else None
        applied_code = session.get('coupon_code', '')
        valid_code, discount_amount, err = calculate_coupon_discount(db, applied_code, subtotal)
        if err:
            session.pop('coupon_code', None)
            valid_code, discount_amount = '', 0.0
    finally:
        db.close()

    return render_template(
        'cart.html', cart=cart, subtotal=subtotal, coupons=coupons,
        applied_code=valid_code, discount_amount=discount_amount, saved_user=saved_user
    )


@app.route('/apply-coupon', methods=['POST'])
def apply_coupon():
    code = (request.form.get('coupon_code') or '').strip().upper()
    cart = session.get('cart') or {}
    subtotal = sum(float(item['price']) * int(item['qty']) for item in cart.values())
    db = get_db()
    try:
        valid_code, discount, err = calculate_coupon_discount(db, code, subtotal)
    finally:
        db.close()
    if err:
        session.pop('coupon_code', None)
        flash(err, 'danger')
    else:
        session['coupon_code'] = valid_code
        flash(f"Coupon {valid_code} applied! You saved ₹{discount:.2f}.", 'success')
    return redirect(url_for('view_cart'))


@app.route('/remove-from-cart/<cart_key>')
def remove_from_cart(cart_key):
    cart = session.get('cart') or {}
    if cart_key in cart:
        del cart[cart_key]
        session['cart'] = cart
    return redirect(url_for('view_cart'))


@app.route('/checkout', methods=['POST'])
@login_required
def checkout():
    cart = session.get('cart') or {}
    if not cart:
        flash('Your cart is empty.', 'warning')
        return redirect(url_for('index'))

    phone = normalize_phone(request.form.get('phone'))
    pincode = (request.form.get('pincode') or '').strip()
    loc = resolve_pincode_location(pincode)
    state = (request.form.get('state') or (loc['state'] if loc else 'Maharashtra')).strip() or 'Maharashtra'
    city = (request.form.get('city') or (loc['city'] if loc and loc['exact_match'] else '')).strip()
    area = (request.form.get('area') or '').strip()
    street_address = (request.form.get('street_address') or '').strip()
    payment_method = (request.form.get('payment_method') or 'Cash on Delivery').strip()
    payment_ref = (request.form.get('payment_ref') or '').strip()

    if len(phone) < 10:
        flash('Please enter a valid 10-digit contact phone number.', 'danger')
        return redirect(url_for('view_cart'))
    if not street_address:
        flash('Please enter your house/building/street address.', 'danger')
        return redirect(url_for('view_cart'))
    if payment_method == 'Prepaid UPI' and not payment_ref:
        flash('Please enter the UPI Transaction Reference ID for Prepaid UPI orders.', 'danger')
        return redirect(url_for('view_cart'))

    ok, msg, _, suggestions, suggestion_only = verify_full_address(pincode, state, city, area)
    if not ok:
        flash(msg, 'danger')
        return redirect(url_for('view_cart'))

    if loc and loc['exact_match']:
        city = loc['city']
        if not area and suggestions:
            area = suggestions[0]
        elif area:
            area = area.title()
    else:
        city = (city or (loc['city'] if loc else 'Maharashtra')).title()
        area = (area or (suggestions[0] if suggestions else 'Main Area')).title()

    if suggestion_only:
        flash(msg, 'info')

    db = get_db()
    try:
        subtotal = 0.0
        summary_lines = []
        for _, item in cart.items():
            product_id = item.get('product_id')
            qty = int(item.get('qty', 0))
            if qty <= 0:
                continue
            prod = db.execute("SELECT stock, name, price FROM products WHERE id = ?", (product_id,)).fetchone()
            if not prod or prod['stock'] < qty:
                db.rollback()
                flash(f"Insufficient stock for {item.get('name', 'item')}. Please update your cart.", 'danger')
                return redirect(url_for('view_cart'))
            db.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (qty, product_id))
            unit_price = float(prod['price'])
            subtotal += unit_price * qty
            summary_lines.append(f"{prod['name']} [Size: {item.get('size', 'M')}] x{qty}")

        if not summary_lines:
            db.rollback()
            flash('Your cart has no valid items.', 'warning')
            return redirect(url_for('view_cart'))

        coupon_code, discount_amount, _ = calculate_coupon_discount(db, session.get('coupon_code', ''), subtotal)
        discounted_subtotal = max(0.0, subtotal - discount_amount)
        shipping_fee = 0.0 if (pincode in STORE_INFO['local_pincodes'] or discounted_subtotal >= STORE_INFO['free_shipping_threshold']) else STORE_INFO['standard_shipping_fee']
        total_amount = round(discounted_subtotal + shipping_fee, 2)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        tracking_code = f"RLN-{secrets.token_hex(3).upper()}"
        items_str = " | ".join(summary_lines)
        cust_name = session.get('user_name', 'Customer')

        if db.is_pg:
            inserted = db.execute('''INSERT INTO orders
                (tracking_code, user_id, customer_name, phone, area, city, state, street_address, pincode, items_summary,
                 coupon_code, discount_amount, total_amount, shipping_fee, payment_method, payment_ref, status, order_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Confirmed', %s)
                RETURNING id''',
                (
                    tracking_code, session['user_id'], cust_name, phone, area, city, state,
                    street_address, pincode, items_str, coupon_code, discount_amount,
                    total_amount, shipping_fee, payment_method, payment_ref, now_str
                )
            ).fetchone()
            order_id = inserted['id']
        else:
            cur = db.execute('''INSERT INTO orders
                (tracking_code, user_id, customer_name, phone, area, city, state, street_address, pincode, items_summary,
                 coupon_code, discount_amount, total_amount, shipping_fee, payment_method, payment_ref, status, order_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?)''',
                (
                    tracking_code, session['user_id'], cust_name, phone, area, city, state,
                    street_address, pincode, items_str, coupon_code, discount_amount,
                    total_amount, shipping_fee, payment_method, payment_ref, now_str
                )
            )
            order_id = cur.lastrowid

        db.execute('''UPDATE users
            SET saved_pincode = ?, saved_state = ?, saved_city = ?, saved_area = ?, saved_street = ?
            WHERE id = ?''',
            (pincode, state, city, area, street_address, session['user_id'])
        )

        track_url = build_order_tracking_url(tracking_code)
        confirm_msg = (
            f"{STORE_INFO['brand']} Order Confirmed! Order #{order_id} (Code: {tracking_code}) "
            f"for {items_str} | Total: Rs.{total_amount:.2f} ({payment_method}). "
            f"Track your order anytime: {track_url}"
        )
        dispatch_outbound_message(db, phone, confirm_msg, message_type='order_confirmation')

        db.commit()
        session['cart'] = {}
        session.pop('coupon_code', None)
        session['last_order_confirmation'] = {
            'order_id': order_id,
            'tracking_code': tracking_code,
            'track_url': track_url,
            'total_amount': total_amount,
            'phone': phone
        }
        flash(f"Order #{order_id} confirmed! Confirmation sent & tracking code: {tracking_code}", 'success')
        return redirect(url_for('my_orders'))
    except Exception as exc:
        db.rollback()
        flash(f'Checkout error: {exc}', 'danger')
        return redirect(url_for('view_cart'))
    finally:
        db.close()


@app.route('/track-order', methods=['GET', 'POST'])
def track_order():
    code_input = (request.values.get('code') or request.values.get('tracking_code') or '').strip().upper()
    phone_input = normalize_phone(request.values.get('phone'))
    matched_order = None

    db = get_db()
    try:
        if code_input:
            if code_input.startswith('#') and code_input[1:].isdigit():
                matched_order = db.execute("SELECT * FROM orders WHERE id = ?", (int(code_input[1:]),)).fetchone()
            elif code_input.isdigit():
                matched_order = db.execute("SELECT * FROM orders WHERE id = ?", (int(code_input),)).fetchone()
            else:
                matched_order = db.execute(
                    "SELECT * FROM orders WHERE UPPER(tracking_code) = ?",
                    (code_input,)
                ).fetchone()
        elif phone_input:
            matched_order = db.execute(
                "SELECT * FROM orders WHERE phone = ? ORDER BY id DESC LIMIT 1",
                (phone_input,)
            ).fetchone()
    finally:
        db.close()

    if (code_input or phone_input) and not matched_order:
        flash('No order matched that tracking code or phone number. Please check and try again.', 'warning')

    stages = ['Confirmed', 'Packed', 'Shipped', 'Out for Delivery', 'Delivered']
    return render_template(
        'track_order.html',
        order=matched_order,
        code_input=code_input,
        phone_input=phone_input,
        stages=stages
    )


@app.route('/track/<tracking_code>')
def track_order_by_code(tracking_code):
    return redirect(url_for('track_order', code=tracking_code))


@app.route('/my-orders')
@login_required
def my_orders():
    db = get_db()
    try:
        orders = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (session['user_id'],)).fetchall()
        last_conf = session.pop('last_order_confirmation', None)
        return render_template('my_orders.html', orders=orders, last_confirmation=last_conf)
    finally:
        db.close()


@app.route('/order/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel_order(order_id):
    db = get_db()
    try:
        order = db.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, session['user_id'])).fetchone()
        if order and order['status'] == 'Confirmed':
            for part in (order['items_summary'] or '').split(' | '):
                if ' x' in part and part.endswith(tuple('0123456789')):
                    try:
                        name_part, qty_str = part.rsplit(' x', 1)
                        qty_val = int(qty_str.strip())
                        prod_name = name_part.split(' [Size:')[0].strip()
                        if qty_val > 0 and prod_name:
                            db.execute("UPDATE products SET stock = stock + ? WHERE name = ?", (qty_val, prod_name))
                    except ValueError:
                        pass
            db.execute("UPDATE orders SET status = 'Cancelled' WHERE id = ?", (order_id,))
            db.commit()
            flash(f'Order #{order_id} has been cancelled and stock restored.', 'info')
        else:
            flash('Only orders in Confirmed status can be cancelled directly.', 'warning')
    except Exception as exc:
        db.rollback()
        flash(f'Could not cancel order: {exc}', 'danger')
    finally:
        db.close()
    return redirect(url_for('my_orders'))


@app.route('/order/<int:order_id>/exchange', methods=['POST'])
@login_required
def request_exchange(order_id):
    note = (request.form.get('exchange_note') or '').strip()
    db = get_db()
    try:
        order = db.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, session['user_id'])).fetchone()
        if order and order['status'] == 'Delivered' and note:
            db.execute("UPDATE orders SET status = 'Exchange Requested', exchange_note = ? WHERE id = ?", (note, order_id))
            db.commit()
            flash(f'7-Day Size Exchange request logged for Order #{order_id}.', 'success')
        else:
            flash('Please enter your exchange size details for a delivered order.', 'warning')
    finally:
        db.close()
    return redirect(url_for('my_orders'))


@app.route('/invoice/<int:order_id>')
@login_required
def view_invoice(order_id):
    db = get_db()
    try:
        if session.get('role') in ('super_admin', 'staff_admin'):
            order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        else:
            order = db.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, session['user_id'])).fetchone()
    finally:
        db.close()
    if not order:
        flash('Invoice not found.', 'danger')
        return redirect(url_for('index'))
    return render_template('invoice.html', order=order)


def _call_llm_assistant(user_message, store_context):
    system_prompt = (
        f"You are the friendly shopping assistant for {STORE_INFO['brand']} "
        f"({STORE_INFO['address']}, Phone: {STORE_INFO['phone']}, Hours: {STORE_INFO['hours']}). "
        f"Help customers with sizes (including S–5XL and waist up to 50), stock availability, "
        f"active coupons, free local delivery in Dhule (PINs 424001–424005), pan-India shipping above ₹1,000, "
        f"7-day size exchanges, and how to track an order on /track-order. Keep answers concise, clear, and helpful.\n\n"
        f"Live Store Context:\n{store_context}"
    )

    gemini_key = os.environ.get('GEMINI_API_KEY', '').strip()
    if gemini_key:
        model_name = (os.environ.get('GEMINI_MODEL') or DEFAULT_GEMINI_MODEL).strip()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={gemini_key}"
        body = json.dumps({
            'systemInstruction': {'parts': [{'text': system_prompt}]},
            'contents': [{'role': 'user', 'parts': [{'text': user_message}]}]
        }).encode('utf-8')
        req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=10) as resp:
            parsed = json.loads(resp.read().decode('utf-8'))
            candidates = parsed.get('candidates') or []
            if candidates:
                parts = ((candidates[0].get('content') or {}).get('parts')) or []
                text = ''.join(p.get('text', '') for p in parts).strip()
                if text:
                    return text

    openai_key = os.environ.get('OPENAI_API_KEY', '').strip()
    if openai_key:
        base_url = os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
        model_name = os.environ.get('OPENAI_MODEL', 'gpt-4o-mini').strip()
        url = f"{base_url}/chat/completions"
        body = json.dumps({
            'model': model_name,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_message}
            ],
            'max_tokens': 350
        }).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=body,
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {openai_key}'},
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            parsed = json.loads(resp.read().decode('utf-8'))
            choices = parsed.get('choices') or []
            if choices:
                text = (((choices[0].get('message') or {}).get('content')) or '').strip()
                if text:
                    return text

    return None


@app.route('/api/chat', methods=['POST'])
def chat_assistant():
    data = request.get_json() or request.form or {}
    msg = (data.get('message') or '').strip()
    if not msg:
        return jsonify({'ok': False, 'reply': 'Please type a question so I can help you.'}), 400

    db = get_db()
    try:
        products = db.execute("SELECT name, category, price, sizes, stock FROM products WHERE stock > 0 ORDER BY id DESC LIMIT 15").fetchall()
        coupons = db.execute("SELECT code, discount_type, discount_value, min_order FROM coupons WHERE is_active = 1").fetchall()
    finally:
        db.close()

    prod_lines = [
        f"- {p['name']} ({p['category']}): ₹{float(p['price']):.0f}, Sizes: {p['sizes']}, Stock: {p['stock']}"
        for p in products
    ]
    coupon_lines = [
        f"- {c['code']}: {c['discount_value']}{'%' if c['discount_type'] == 'percent' else ' flat off'} (min ₹{float(c['min_order']):.0f})"
        for c in coupons
    ]
    context_text = (
        "Available Products:\n" + ("\n".join(prod_lines) if prod_lines else "No items currently in stock.") +
        "\nActive Coupons:\n" + ("\n".join(coupon_lines) if coupon_lines else "None right now.")
    )

    try:
        llm_reply = _call_llm_assistant(msg, context_text)
    except Exception as exc:
        app.logger.warning("LLM chat fallback triggered: %s", exc)
        llm_reply = None

    if llm_reply:
        return jsonify({'ok': True, 'reply': llm_reply, 'source': 'llm'})

    q = msg.lower()
    if any(k in q for k in ('track', 'order', 'status', 'where is my')):
        reply = (
            f"You can track any order easily on our Track Order page ({url_for('track_order', _external=True)}) "
            f"using your Tracking Code (e.g., RLN-...) or Order ID / phone number, or view all orders under My Orders."
        )
    elif any(k in q for k in ('coupon', 'discount', 'offer', 'festive', 'dhule100')):
        c_summary = ", ".join(f"{c['code']} (min ₹{float(c['min_order']):.0f})" for c in coupons) or "FESTIVE10 / DHULE100"
        reply = f"Active coupons at {STORE_INFO['brand']}: {c_summary}. Apply your code inside the Cart page before checkout."
    elif any(k in q for k in ('shipping', 'delivery', 'pincode', 'pin', 'dhule')):
        reply = (
            f"We offer FREE local delivery across Dhule PIN codes (424001–424005) and free shipping on orders "
            f"above ₹{STORE_INFO['free_shipping_threshold']:.0f} (otherwise ₹{STORE_INFO['standard_shipping_fee']:.0f})."
        )
    elif any(k in q for k in ('address', 'location', 'hours', 'open', 'timing', 'phone', 'contact')):
        reply = (
            f"Visit {STORE_INFO['brand']} at {STORE_INFO['address']}. "
            f"Store hours: {STORE_INFO['hours']} | Phone: {STORE_INFO['phone']}."
        )
    elif any(k in q for k in ('size', '3xl', '4xl', '5xl', 'exchange', 'return')):
        reply = (
            f"We stock regular and big sizes (including 3XL–5XL and waist sizes up to 50) and offer a 7-day size exchange "
            f"on eligible delivered orders. Need help with a specific item? Call us at {STORE_INFO['phone']}."
        )
    else:
        top_names = ", ".join(p['name'] for p in products[:5]) or "men's shirts, jeans, and ethnic wear"
        reply = (
            f"Welcome to {STORE_INFO['brand']} ({STORE_INFO['address']})! Current in-stock highlights include {top_names}. "
            f"Ask me about sizes, coupons, Dhule delivery, or order tracking on /track-order."
        )

    return jsonify({'ok': True, 'reply': reply, 'source': 'store_assistant'})


@app.route('/admin')
@admin_required
def admin_dashboard():
    db = get_db()
    try:
        products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        orders = db.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
        tickets = db.execute("SELECT * FROM support_tickets ORDER BY id DESC").fetchall()
        banners = db.execute("SELECT * FROM promo_banners ORDER BY id DESC").fetchall()
        coupons = db.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()
        messages_log = db.execute("SELECT * FROM outbound_messages ORDER BY id DESC LIMIT 30").fetchall()
        admin_users = []
        if session.get('role') == 'super_admin':
            admin_users = db.execute(
                "SELECT id, name, phone, role, created_at FROM users WHERE role IN ('super_admin', 'staff_admin')"
            ).fetchall()
        total_revenue = sum(float(o['total_amount']) for o in orders if o['status'] != 'Cancelled')
        low_stock_count = sum(1 for p in products if int(p['stock']) <= 5)
        return render_template(
            'admin.html', products=products, orders=orders, tickets=tickets,
            banners=banners, coupons=coupons, messages_log=messages_log,
            admin_users=admin_users, total_revenue=total_revenue, low_stock_count=low_stock_count
        )
    finally:
        db.close()


@app.route('/admin/change-password', methods=['POST'])
@admin_required
def change_admin_password():
    current_password = request.form.get('current_password') or ''
    new_password = request.form.get('new_password') or ''
    confirm_password = request.form.get('confirm_password') or ''

    if len(new_password) < 6:
        flash('New admin password must be at least 6 characters.', 'danger')
        return redirect(url_for('admin_dashboard'))
    if new_password != confirm_password:
        flash('New password and confirmation do not match.', 'danger')
        return redirect(url_for('admin_dashboard'))

    db = get_db()
    try:
        user = db.execute("SELECT id, password FROM users WHERE id = ?", (session['user_id'],)).fetchone()
        if not user or not check_password_hash(user['password'], current_password):
            flash('Current password is incorrect.', 'danger')
            return redirect(url_for('admin_dashboard'))
        db.execute("UPDATE users SET password = ? WHERE id = ?", (generate_password_hash(new_password), user['id']))
        db.commit()
        flash('Admin password updated successfully.', 'success')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/update-product/<int:product_id>', methods=['POST'])
@admin_required
def update_product_inline(product_id):
    try:
        price = float(request.form.get('price') or 0)
        stock = int(request.form.get('stock') or 0)
    except ValueError:
        flash('Invalid price or stock value.', 'danger')
        return redirect(url_for('admin_dashboard'))
    if price < 0 or stock < 0:
        flash('Price and stock cannot be negative.', 'danger')
        return redirect(url_for('admin_dashboard'))
    db = get_db()
    try:
        db.execute("UPDATE products SET price = ?, stock = ? WHERE id = ?", (price, stock, product_id))
        db.commit()
        flash(f'Stock updated to {stock} and price to ₹{price:.2f}.', 'success')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/add-coupon', methods=['POST'])
@admin_required
def add_coupon():
    code = (request.form.get('code') or '').strip().upper()
    discount_type = request.form.get('discount_type') or 'percent'
    try:
        discount_value = float(request.form.get('discount_value') or 0)
        min_order = float(request.form.get('min_order') or 0)
    except ValueError:
        flash('Enter numeric values for discount and minimum order.', 'danger')
        return redirect(url_for('admin_dashboard'))
    if not code or discount_value <= 0:
        flash('Enter a valid coupon code and discount amount.', 'danger')
        return redirect(url_for('admin_dashboard'))
    db = get_db()
    try:
        db.execute(
            "INSERT INTO coupons (code, discount_type, discount_value, min_order, is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (code, discount_type, discount_value, min_order, datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        db.commit()
        flash(f'Coupon {code} created!', 'success')
    except Exception:
        db.rollback()
        flash(f'Coupon {code} already exists.', 'danger')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/delete-coupon/<int:coupon_id>', methods=['POST'])
@admin_required
def delete_coupon(coupon_id):
    db = get_db()
    try:
        db.execute("DELETE FROM coupons WHERE id = ?", (coupon_id,))
        db.commit()
        flash('Coupon removed.', 'info')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/add-banner', methods=['POST'])
@admin_required
def add_banner():
    tag = (request.form.get('tag') or 'SPECIAL OFFER').strip().upper()
    title = (request.form.get('title') or '').strip()
    subtitle = (request.form.get('subtitle') or '').strip()
    cta_text = (request.form.get('cta_text') or 'Shop Now').strip()
    cta_category = (request.form.get('cta_category') or '').strip()
    theme = (request.form.get('theme') or 'amber').strip()
    if not title:
        flash('Banner headline is required.', 'danger')
        return redirect(url_for('admin_dashboard'))
    db = get_db()
    try:
        db.execute(
            "INSERT INTO promo_banners (tag, title, subtitle, cta_text, cta_category, theme, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
            (tag, title, subtitle, cta_text, cta_category, theme, datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        db.commit()
        flash('Homepage advertisement banner published!', 'success')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/toggle-banner/<int:banner_id>', methods=['POST'])
@admin_required
def toggle_banner(banner_id):
    db = get_db()
    try:
        db.execute("UPDATE promo_banners SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (banner_id,))
        db.commit()
        flash('Banner visibility updated.', 'info')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/delete-banner/<int:banner_id>', methods=['POST'])
@admin_required
def delete_banner(banner_id):
    db = get_db()
    try:
        db.execute("DELETE FROM promo_banners WHERE id = ?", (banner_id,))
        db.commit()
        flash('Banner removed.', 'info')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/add-product', methods=['POST'])
@admin_required
def add_product():
    sku = (request.form.get('sku') or '').strip().upper()
    name = (request.form.get('name') or '').strip()
    category = (request.form.get('category') or '').strip()
    try:
        price = float(request.form.get('price') or 0)
        stock = int(request.form.get('stock') or 0)
    except ValueError:
        flash('Invalid price or stock value.', 'danger')
        return redirect(url_for('admin_dashboard'))
    sizes = (request.form.get('sizes') or '').strip().upper()
    badge = (request.form.get('badge') or '').strip()
    fabric_care = (request.form.get('fabric_care') or '').strip()
    description = (request.form.get('description') or '').strip()

    if not sku or not name or not category or not sizes:
        flash('SKU, Name, Category, and Sizes are required.', 'danger')
        return redirect(url_for('admin_dashboard'))

    files_list = request.files.getlist('images') + request.files.getlist('image')
    urls_raw = (request.form.get('image_urls') or request.form.get('image_url') or '').strip()

    db = get_db()
    try:
        db.execute(
            "INSERT INTO products (sku, name, category, price, sizes, stock, image, description, badge, fabric_care) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, ?)",
            (sku, name, category, price, sizes, stock, description, badge, fabric_care)
        )
        new_prod = db.execute("SELECT id FROM products WHERE sku = ?", (sku,)).fetchone()
        _, img_warn = save_multiple_product_images(db, new_prod['id'], sku, files_list, urls_raw, replace_existing=True)
        db.commit()
        if img_warn:
            flash(f'Product {name} ({sku}) saved with note: {img_warn}', 'warning')
        else:
            flash(f'Product {name} ({sku}) published with persistent gallery images.', 'success')
    except (sqlite3.IntegrityError,) + ((psycopg2.IntegrityError,) if HAS_PSYCOPG2 else ()):
        db.rollback()
        flash(f'SKU {sku} already exists.', 'danger')
    except Exception as exc:
        db.rollback()
        flash(f'Could not save product: {exc}', 'danger')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/update-product-image/<int:product_id>', methods=['POST'])
@admin_required
def update_product_image(product_id):
    files_list = request.files.getlist('images') + request.files.getlist('image')
    urls_raw = (request.form.get('image_urls') or request.form.get('image_url') or '').strip()
    replace_mode = request.form.get('replace_images') == '1'

    has_files = any(f and f.filename for f in files_list)
    if not has_files and not urls_raw:
        flash('Please select one or more image files or paste valid image URLs.', 'warning')
        return redirect(url_for('admin_dashboard'))

    db = get_db()
    try:
        saved_first, warn = save_multiple_product_images(
            db, product_id, f"prod_{product_id}", files_list, urls_raw, replace_existing=replace_mode
        )
        db.commit()
        if warn and not saved_first:
            flash(warn, 'danger')
        elif warn:
            flash(f'Images saved with warning: {warn}', 'warning')
        else:
            flash('Product images updated successfully.', 'success')
    except Exception as exc:
        db.rollback()
        flash(f'Image update failed: {exc}', 'danger')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/update-order/<int:order_id>', methods=['POST'])
@admin_required
def update_order_status(order_id):
    new_status = (request.form.get('status') or '').strip()
    allowed_statuses = {'Confirmed', 'Packed', 'Shipped', 'Out for Delivery', 'Delivered', 'Exchange Requested', 'Cancelled'}
    if new_status not in allowed_statuses:
        flash('Invalid order status.', 'danger')
        return redirect(url_for('admin_dashboard'))
    db = get_db()
    try:
        order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
        if order:
            t_code = order['tracking_code'] or f"ORD-{order_id}"
            track_url = build_order_tracking_url(t_code)
            status_msg = (
                f"{STORE_INFO['brand']} Update: Order #{order_id} ({t_code}) is now *{new_status}*. "
                f"Track live status: {track_url}"
            )
            dispatch_outbound_message(db, order['phone'], status_msg, message_type='order_status_update')
        db.commit()
        flash(f'Order #{order_id} updated to {new_status} and notification dispatched.', 'success')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/delete-product/<int:product_id>', methods=['POST'])
@admin_required
def delete_product(product_id):
    db = get_db()
    try:
        db.execute("DELETE FROM product_images WHERE product_id = ?", (product_id,))
        db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        db.commit()
        flash('Product deleted.', 'info')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/create-staff-admin', methods=['POST'])
@super_admin_required
def create_staff_admin():
    name = (request.form.get('staff_name') or '').strip()
    phone = normalize_phone(request.form.get('staff_phone'))
    password = (request.form.get('staff_password') or '').strip()
    if not name or len(phone) < 10 or len(password) < 6:
        flash('Provide a name, valid 10-digit phone/login ID, and password (6+ chars).', 'danger')
        return redirect(url_for('admin_dashboard'))
    db = get_db()
    try:
        if db.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone():
            flash('That phone/login ID is already in use.', 'danger')
            return redirect(url_for('admin_dashboard'))
        db.execute(
            "INSERT INTO users (name, phone, password, role, phone_verified, created_at) VALUES (?, ?, ?, 'staff_admin', 1, ?)",
            (name, phone, generate_password_hash(password), datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        db.commit()
        flash(f'Dedicated admin login created for {name} (Login ID: {phone}).', 'success')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/revoke-staff-admin/<int:user_id>', methods=['POST'])
@super_admin_required
def revoke_staff_admin(user_id):
    db = get_db()
    try:
        db.execute("DELETE FROM users WHERE id = ? AND role = 'staff_admin'", (user_id,))
        db.commit()
        flash('Staff admin access revoked.', 'info')
    finally:
        db.close()
    return redirect(url_for('admin_dashboard'))


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)