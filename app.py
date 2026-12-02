import os
import re
import sqlite3
from functools import wraps
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "relan-mens-wear-production-secret")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("SQLITE_PATH", os.path.join(BASE_DIR, "store.db"))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

# Admin Credentials
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "relanadmin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Relan@2005")

# Delivery PIN Code Rules (6-digit Indian PIN system)
DHULE_LOCAL_PINCODES = {
    "424001": "Dhule City / Agra Road (Same-Day / Store Pickup & COD Available)",
    "424002": "Deopur, Dhule (Next-Day Delivery & COD Available)",
    "424004": "MIDC Avdhan, Dhule (Next-Day Delivery & COD Available)",
    "424005": "Sakri Road / Mohadi, Dhule (Next-Day Delivery & COD Available)",
    "424006": "Walwadi / Gondur, Dhule (Next-Day Delivery & COD Available)",
}


def validate_indian_pincode(pincode: str):
    """Validates a 6-digit Indian PIN code and returns serviceability tier."""
    code = (pincode or "").strip()
    if not re.fullmatch(r"[1-9][0-9]{5}", code):
        return {
            "valid": False,
            "zone": "invalid",
            "cod_allowed": False,
            "message": "Enter a valid 6-digit Indian PIN code (cannot start with 0).",
        }

    if code in DHULE_LOCAL_PINCODES:
        return {
            "valid": True,
            "zone": "local",
            "cod_allowed": True,
            "message": f"Serviceable — {DHULE_LOCAL_PINCODES[code]}",
        }

    if code.startswith(("40", "41", "42", "43", "44")):
        return {
            "valid": True,
            "zone": "maharashtra",
            "cod_allowed": True,
            "message": "Serviceable — Maharashtra Standard Courier (2–4 Business Days, COD & Prepaid).",
        }

    return {
        "valid": True,
        "zone": "national",
        "cod_allowed": False,
        "message": "Serviceable — All-India Express Courier (4–7 Business Days, Prepaid / UPI).",
    }


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            default_pincode TEXT DEFAULT '',
            default_address TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT NOT NULL UNIQUE,
            brand TEXT NOT NULL DEFAULT 'Relan Studio',
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            mrp REAL NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL DEFAULT 10,
            sizes TEXT NOT NULL DEFAULT 'M,L,XL,XXL',
            rating REAL NOT NULL DEFAULT 4.6,
            image_url TEXT NOT NULL,
            description TEXT DEFAULT ''
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS banners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            badge TEXT NOT NULL DEFAULT 'NEW ARRIVAL',
            title TEXT NOT NULL,
            subtitle TEXT NOT NULL DEFAULT '',
            cta_text TEXT NOT NULL DEFAULT 'Shop Now',
            cta_link TEXT NOT NULL DEFAULT '/#catalog',
            image_url TEXT DEFAULT '',
            theme TEXT NOT NULL DEFAULT 'from-slate-950 via-slate-900 to-rose-950',
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            pincode TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL,
            order_note TEXT DEFAULT '',
            items_summary TEXT NOT NULL DEFAULT '',
            payment_method TEXT NOT NULL DEFAULT 'COD',
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Confirmed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    if db.execute("SELECT COUNT(*) FROM banners").fetchone()[0] == 0:
        db.executemany(
            """
            INSERT INTO banners (badge, title, subtitle, cta_text, cta_link, image_url, theme, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            [
                (
                    "FESTIVE & WEDDING EDIT",
                    "Sharp Menswear & Royal Indo-Western Sets",
                    "Curated ethnic wear, linen shirts, and tailored fits available in store and online.",
                    "Shop Ethnic Wear",
                    "/?category=Ethnic+Wear#catalog",
                    "https://images.unsplash.com/photo-1594938298603-c8148c4dae35?auto=format&fit=crop&w=1200&q=80",
                    "from-slate-950 via-slate-900 to-rose-950",
                ),
                (
                    "BIG SIZE SPECIALISTS",
                    "Comfort Fit 3XL–5XL & Waist 40–50",
                    "Full range of shirts, trousers, and denim crafted for effortless comfort without compromise.",
                    "Explore Big Sizes",
                    "/?size=big#catalog",
                    "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?auto=format&fit=crop&w=1200&q=80",
                    "from-zinc-950 via-neutral-900 to-amber-950",
                ),
            ],
        )

    if db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        db.executemany(
            """
            INSERT INTO products
            (sku, brand, name, category, mrp, price, stock, sizes, rating, image_url, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "RM101",
                    "Relan Classic",
                    "Pure Linen Mandarin Collar Shirt",
                    "Shirts",
                    1899.0,
                    1299.0,
                    18,
                    "S,M,L,XL,XXL,3XL,4XL,5XL",
                    4.7,
                    "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?auto=format&fit=crop&w=800&q=80",
                    "Breathable pure cotton-linen weave tailored for all-day comfort.",
                ),
                (
                    "RM102",
                    "Relan Royal",
                    "Maroon Embroidered Indo-Western Set",
                    "Ethnic Wear",
                    4999.0,
                    3499.0,
                    7,
                    "M,L,XL,XXL,3XL,4XL",
                    4.9,
                    "https://images.unsplash.com/photo-1594938298603-c8148c4dae35?auto=format&fit=crop&w=800&q=80",
                    "Rich maroon festive Indo-Western jacket paired with tailored trousers.",
                ),
                (
                    "RM103",
                    "Relan Denim Co.",
                    "Stretch Dark Indigo Tapered Jeans",
                    "Trousers & Jeans",
                    2299.0,
                    1499.0,
                    24,
                    "30,32,34,36,38,40,42,44,46,48,50",
                    4.6,
                    "https://images.unsplash.com/photo-1542272604-787c3835535d?auto=format&fit=crop&w=800&q=80",
                    "Mid-rise dark wash stretch denim engineered for durability.",
                ),
            ],
        )

    db.commit()
    db.close()


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return decorated


def customer_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return decorated


@app.context_processor
def inject_globals():
    cart = session.get("cart", [])
    wishlist = session.get("wishlist", [])
    return {
        "cart_items": cart,
        "cart_count": sum(item["qty"] for item in cart),
        "cart_subtotal": sum(item["price"] * item["qty"] for item in cart),
        "wishlist_skus": wishlist,
        "wishlist_count": len(wishlist),
        "is_admin": bool(session.get("is_admin")),
        "current_user_name": session.get("user_name"),
        "current_user_phone": session.get("user_phone"),
        "has_db_url": bool(DATABASE_URL),
    }


@app.after_request
def disable_stale_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


# ---------------- AUTHENTICATION ROUTES ----------------

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")

        if identifier == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session.clear()
            session["is_admin"] = True
            session["user_name"] = "Relan Admin"
            return redirect(url_for("admin"))

        clean_phone = re.sub(r"\D", "", identifier)[-10:]
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE phone = ?", (clean_phone,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["is_admin"] = False
            session["user_id"] = user["id"]
            session["user_name"] = user["full_name"]
            session["user_phone"] = user["phone"]
            if next_url and next_url.startswith("/") and not next_url.startswith("/admin"):
                return redirect(next_url)
            return redirect(url_for("index"))

        error = "Invalid mobile number / username or password."

    return render_template("login.html", error=error, next_url=next_url)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = re.sub(r"\D", "", request.form.get("phone", ""))[-10:]
        password = request.form.get("password", "")
        pincode = request.form.get("pincode", "").strip()
        address = request.form.get("address", "").strip()

        if len(phone) != 10:
            error = "Please enter a valid 10-digit mobile number."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif pincode and not validate_indian_pincode(pincode)["valid"]:
            error = "Please enter a valid 6-digit PIN code."
        elif full_name:
            db = get_db()
            try:
                cur = db.execute(
                    """
                    INSERT INTO users (full_name, phone, password_hash, default_pincode, default_address)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (full_name, phone, generate_password_hash(password), pincode, address),
                )
                db.commit()
                session["is_admin"] = False
                session["user_id"] = cur.lastrowid
                session["user_name"] = full_name
                session["user_phone"] = phone
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                error = "An account with this mobile number already exists. Please log in."
        else:
            error = "Full name, mobile number, and password are required."

    return render_template("register.html", error=error)


@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    error = None
    success = None
    if request.method == "POST":
        phone = re.sub(r"\D", "", request.form.get("phone", ""))[-10:]
        new_password = request.form.get("new_password", "")

        if len(phone) != 10:
            error = "Enter your registered 10-digit mobile number."
        elif len(new_password) < 6:
            error = "New password must be at least 6 characters."
        else:
            db = get_db()
            user = db.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
            if not user:
                error = "No customer account found with this mobile number."
            else:
                db.execute(
                    "UPDATE users SET password_hash = ? WHERE phone = ?",
                    (generate_password_hash(new_password), phone),
                )
                db.commit()
                success = "Password updated via mobile verification. You can now log in."

    return render_template("reset_password.html", error=error, success=success)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------------- STOREFRONT & PIN VERIFICATION ----------------

@app.route("/api/verify-pincode/<pincode>")
def api_verify_pincode(pincode):
    return jsonify(validate_indian_pincode(pincode))


@app.route("/")
def index():
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    sort = request.args.get("sort", "newest").strip()
    size_filter = request.args.get("size", "").strip()

    db = get_db()
    banners = db.execute("SELECT * FROM banners WHERE is_active = 1 ORDER BY id DESC").fetchall()

    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if category:
        query += " AND category = ?"
        params.append(category)
    if search:
        query += " AND (name LIKE ? OR sku LIKE ? OR brand LIKE ? OR category LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like, like])
    if size_filter == "big":
        query += " AND (sizes LIKE '%3XL%' OR sizes LIKE '%4XL%' OR sizes LIKE '%5XL%' OR sizes LIKE '%40%' OR sizes LIKE '%44%' OR sizes LIKE '%50%')"

    sort_map = {
        "newest": "ORDER BY id DESC",
        "price_asc": "ORDER BY price ASC",
        "price_desc": "ORDER BY price DESC",
        "rating": "ORDER BY rating DESC",
    }
    query += " " + sort_map.get(sort, "ORDER BY id DESC")

    products = db.execute(query, params).fetchall()
    categories = [
        row["category"]
        for row in db.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
    ]

    return render_template(
        "index.html",
        banners=banners,
        products=products,
        categories=categories,
        active_category=category,
        search=search,
        sort=sort,
        size_filter=size_filter,
    )


@app.route("/product/<sku>")
def product_detail(sku):
    db = get_db()
    product = db.execute("SELECT * FROM products WHERE sku = ?", (sku,)).fetchone()
    if not product:
        return redirect(url_for("index"))
    return render_template("product.html", product=product)


@app.route("/wishlist")
def view_wishlist():
    wishlist = session.get("wishlist", [])
    products = []
    if wishlist:
        db = get_db()
        placeholders = ",".join("?" for _ in wishlist)
        products = db.execute(
            f"SELECT * FROM products WHERE sku IN ({placeholders})", wishlist
        ).fetchall()
    return render_template("wishlist.html", products=products)


@app.route("/wishlist/toggle/<sku>", methods=["POST"])
def toggle_wishlist(sku):
    wishlist = session.get("wishlist", [])
    if sku in wishlist:
        wishlist.remove(sku)
    else:
        wishlist.append(sku)
    session["wishlist"] = wishlist
    session.modified = True
    return redirect(request.referrer or url_for("index"))


@app.route("/cart/add", methods=["POST"])
def add_to_cart():
    sku = request.form.get("sku", "").strip()
    size = request.form.get("size", "").strip()
    qty = max(1, int(request.form.get("qty", 1)))

    db = get_db()
    product = db.execute("SELECT * FROM products WHERE sku = ?", (sku,)).fetchone()
    if not product or product["stock"] <= 0:
        return redirect(url_for("index"))

    if not size:
        available_sizes = [s.strip() for s in product["sizes"].split(",") if s.strip()]
        size = available_sizes[0] if available_sizes else "Free Size"

    cart = session.get("cart", [])
    item_key = f"{sku}::{size}"

    for item in cart:
        if item["key"] == item_key:
            item["qty"] = min(product["stock"], item["qty"] + qty)
            break
    else:
        cart.append(
            {
                "key": item_key,
                "sku": product["sku"],
                "brand": product["brand"],
                "name": product["name"],
                "size": size,
                "price": float(product["price"]),
                "qty": min(product["stock"], qty),
                "image_url": product["image_url"],
            }
        )

    session["cart"] = cart
    session.modified = True
    return redirect(request.referrer or url_for("view_cart"))


@app.route("/cart/update", methods=["POST"])
def update_cart():
    item_key = request.form.get("key", "")
    action = request.form.get("action", "")
    cart = session.get("cart", [])

    updated = []
    for item in cart:
        if item["key"] == item_key:
            if action == "inc":
                item["qty"] += 1
                updated.append(item)
            elif action == "dec" and item["qty"] > 1:
                item["qty"] -= 1
                updated.append(item)
            elif action == "remove":
                continue
        else:
            updated.append(item)

    session["cart"] = updated
    session.modified = True
    return redirect(request.referrer or url_for("view_cart"))


@app.route("/cart")
def view_cart():
    user_profile = None
    if session.get("user_id"):
        db = get_db()
        user_profile = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    return render_template("cart.html", user_profile=user_profile, checkout_error=request.args.get("error"))


@app.route("/checkout", methods=["POST"])
def checkout():
    if session.get("is_admin"):
        return redirect(url_for("admin"))

    if not session.get("user_id"):
        return redirect(url_for("login", next="/cart"))

    cart = session.get("cart", [])
    if not cart:
        return redirect(url_for("view_cart"))

    customer_name = request.form.get("customer_name", "").strip()
    phone = re.sub(r"\D", "", request.form.get("phone", ""))[-10:]
    pincode = request.form.get("pincode", "").strip()
    address = request.form.get("address", "").strip()
    order_note = request.form.get("order_note", "").strip()
    payment_method = request.form.get("payment_method", "COD").strip()

    pin_check = validate_indian_pincode(pincode)
    if not pin_check["valid"]:
        return redirect(url_for("view_cart", error=pin_check["message"]))

    if payment_method == "COD" and not pin_check["cod_allowed"]:
        return redirect(
            url_for("view_cart", error="Cash on Delivery is available for Maharashtra PIN codes only. Please choose UPI / Prepaid.")
        )

    if len(phone) != 10 or not customer_name or not address:
        return redirect(url_for("view_cart", error="Please enter valid name, 10-digit mobile number, and full address."))

    total = sum(item["price"] * item["qty"] for item in cart)
    summary = " | ".join(
        f"{i['name']} [SKU:{i['sku']}, Size:{i['size']}] x{i['qty']} (₹{int(i['price'] * i['qty'])})"
        for i in cart
    )

    db = get_db()
    cur = db.execute(
        """
        INSERT INTO orders (user_id, customer_name, phone, pincode, address, order_note, items_summary, payment_method, total)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session["user_id"], customer_name, phone, pincode, address, order_note, summary, payment_method, total),
    )
    order_id = cur.lastrowid

    db.execute(
        "UPDATE users SET default_pincode = ?, default_address = ? WHERE id = ?",
        (pincode, address, session["user_id"]),
    )

    for item in cart:
        db.execute(
            "UPDATE products SET stock = MAX(0, stock - ?) WHERE sku = ?",
            (item["qty"], item["sku"]),
        )
    db.commit()
    session.pop("cart", None)
    return redirect(url_for("order_success", order_id=order_id))


@app.route("/my-orders")
@customer_required
def my_orders():
    db = get_db()
    orders = db.execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
        (session["user_id"],),
    ).fetchall()
    return render_template("my_orders.html", orders=orders)


@app.route("/order-success/<int:order_id>")
@customer_required
def order_success(order_id):
    db = get_db()
    order = db.execute(
        "SELECT * FROM orders WHERE id = ? AND user_id = ?",
        (order_id, session["user_id"]),
    ).fetchone()
    if not order:
        return redirect(url_for("index"))
    return render_template("order_success.html", order=order)


# ---------------- PROTECTED ADMIN ROUTES ----------------

@app.route("/api/orders/count")
@admin_required
def api_orders_count():
    db = get_db()
    latest = db.execute("SELECT COUNT(*) as cnt, MAX(id) as max_id FROM orders").fetchone()
    return jsonify({"count": latest["cnt"], "latest_id": latest["max_id"] or 0})


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    db = get_db()
    error = None

    if request.method == "POST":
        form_type = request.form.get("form_type", "product")

        if form_type == "banner":
            badge = request.form.get("badge", "SPECIAL OFFER").strip()
            title = request.form.get("title", "").strip()
            subtitle = request.form.get("subtitle", "").strip()
            cta_text = request.form.get("cta_text", "Shop Now").strip()
            cta_link = request.form.get("cta_link", "/#catalog").strip()
            image_url = request.form.get("image_url", "").strip()
            theme = request.form.get("theme", "from-slate-950 via-slate-900 to-rose-950").strip()

            if title:
                db.execute(
                    """
                    INSERT INTO banners (badge, title, subtitle, cta_text, cta_link, image_url, theme, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (badge, title, subtitle, cta_text, cta_link, image_url, theme),
                )
                db.commit()
                return redirect(url_for("admin"))
            else:
                error = "Banner headline is required."

        else:
            sku = request.form.get("sku", "").strip().upper()
            brand = request.form.get("brand", "Relan Studio").strip()
            name = request.form.get("name", "").strip()
            category = request.form.get("category", "").strip()
            mrp = float(request.form.get("mrp", 0))
            price = float(request.form.get("price", 0))
            stock = int(request.form.get("stock", 0))
            selected_sizes = request.form.getlist("sizes")
            custom_sizes = request.form.get("custom_sizes", "").strip()
            if custom_sizes:
                selected_sizes.extend([s.strip() for s in custom_sizes.split(",") if s.strip()])
            sizes = ",".join(dict.fromkeys(selected_sizes))

            image_url = request.form.get("image_url", "").strip()
            description = request.form.get("description", "").strip()

            if not sizes:
                error = "Please select at least one available size for the product."
            elif sku and name and category and image_url:
                try:
                    db.execute(
                        """
                        INSERT INTO products (sku, brand, name, category, mrp, price, stock, sizes, image_url, description)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sku, brand, name, category, mrp or price, price, stock, sizes, image_url, description),
                    )
                    db.commit()
                    return redirect(url_for("admin"))
                except sqlite3.IntegrityError:
                    error = f"SKU '{sku}' already exists."
            else:
                error = "SKU, Name, Category, Sizes, and Image URL are required."

    order_status = request.args.get("order_status", "All").strip()
    order_q = request.args.get("order_q", "").strip()

    order_sql = "SELECT * FROM orders WHERE 1=1"
    order_params = []
    if order_status and order_status != "All":
        order_sql += " AND status = ?"
        order_params.append(order_status)
    if order_q:
        order_sql += " AND (customer_name LIKE ? OR phone LIKE ? OR pincode LIKE ? OR items_summary LIKE ?)"
        like_q = f"%{order_q}%"
        order_params.extend([like_q, like_q, like_q, like_q])
    order_sql += " ORDER BY id DESC"

    products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    banners = db.execute("SELECT * FROM banners ORDER BY id DESC").fetchall()
    orders = db.execute(order_sql, order_params).fetchall()
    all_orders = db.execute("SELECT total FROM orders").fetchall()
    total_revenue = sum(o["total"] for o in all_orders)
    low_stock_count = sum(1 for p in products if p["stock"] <= 5)

    return render_template(
        "admin.html",
        products=products,
        banners=banners,
        orders=orders,
        all_orders_count=len(all_orders),
        order_status=order_status,
        order_q=order_q,
        total_revenue=total_revenue,
        low_stock_count=low_stock_count,
        error=error,
    )


@app.route("/admin/product/<sku>/edit", methods=["POST"])
@admin_required
def admin_edit_product(sku):
    mrp = float(request.form.get("mrp", 0))
    price = float(request.form.get("price", 0))
    stock = max(0, int(request.form.get("stock", 0)))
    db = get_db()
    db.execute(
        "UPDATE products SET mrp = ?, price = ?, stock = ? WHERE sku = ?",
        (mrp or price, price, stock, sku),
    )
    db.commit()
    return redirect(url_for("admin"))


@app.route("/admin/banner/<int:banner_id>/toggle", methods=["POST"])
@admin_required
def admin_toggle_banner(banner_id):
    db = get_db()
    db.execute("UPDATE banners SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (banner_id,))
    db.commit()
    return redirect(url_for("admin"))


@app.route("/admin/banner/<int:banner_id>/delete", methods=["POST"])
@admin_required
def admin_delete_banner(banner_id):
    db = get_db()
    db.execute("DELETE FROM banners WHERE id = ?", (banner_id,))
    db.commit()
    return redirect(url_for("admin"))


@app.route("/admin/product/<sku>/delete", methods=["POST"])
@admin_required
def admin_delete_product(sku):
    db = get_db()
    db.execute("DELETE FROM products WHERE sku = ?", (sku,))
    db.commit()
    return redirect(url_for("admin"))


@app.route("/admin/product/<sku>/stock", methods=["POST"])
@admin_required
def admin_update_stock(sku):
    delta = int(request.form.get("delta", 0))
    db = get_db()
    db.execute("UPDATE products SET stock = MAX(0, stock + ?) WHERE sku = ?", (delta, sku))
    db.commit()
    return redirect(url_for("admin"))


@app.route("/admin/order/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_order_status(order_id):
    status = request.form.get("status", "Confirmed")
    db = get_db()
    db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    db.commit()
    return redirect(url_for("admin"))


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)