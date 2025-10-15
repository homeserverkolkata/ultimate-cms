
import os, io, hmac, hashlib, json
from datetime import datetime, timedelta
from collections import defaultdict
from urllib.parse import quote
from dotenv import load_dotenv

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, send_file, jsonify, abort, Response
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

import qrcode
from PIL import Image

try:
    import razorpay
except Exception:
    razorpay = None

load_dotenv()

app = Flask(__name__, static_folder='static', template_folder='templates')
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev_change_me')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///site.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(app.static_folder, 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'admin_login'


# ----------------- Models -----------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='admin')  # admin|editor|viewer
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SiteSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    site_name = db.Column(db.String(120), default="NovaCMS Ultimate")
    tagline = db.Column(db.String(255), default="Build • Edit • Animate • Accept Payments")
    footer_text = db.Column(db.String(255), default="Built with ❤️ using Flask")
    upi_id = db.Column(db.String(120), default="")
    upi_name = db.Column(db.String(120), default="")
    rzp_key_id = db.Column(db.String(160), default="")
    rzp_key_secret = db.Column(db.String(160), default="")
    active_theme_id = db.Column(db.Integer, db.ForeignKey('theme.id'), nullable=True)


class Theme(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    gradient_from = db.Column(db.String(20), default='#14b8a6')
    gradient_to = db.Column(db.String(20), default='#06b6d4')
    text_color = db.Column(db.String(20), default='#ffffff')
    # design tokens (json as string to avoid migrations)
    tokens_json = db.Column(db.Text, default="{}")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    settings = db.relationship('SiteSettings', backref='active_theme', uselist=False, lazy=True)


class Page(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.Text, default="")
    meta_title = db.Column(db.String(160), default="")
    meta_description = db.Column(db.String(255), default="")
    hero_image = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    sections = db.relationship('PageSection', backref='page', lazy=True, order_by='PageSection.order')


class PageSection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False)
    type = db.Column(db.String(40), nullable=False)  # hero|richtext|cards|gallery|faq
    title = db.Column(db.String(160), default="")
    order = db.Column(db.Integer, default=0)
    content_json = db.Column(db.Text, default="{}")  # style, anim, content


class Card(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    subtitle = db.Column(db.String(255), default="")
    cta_text = db.Column(db.String(80), default="Learn more")
    cta_link = db.Column(db.String(255), default="/")
    image_url = db.Column(db.String(255), default="/static/img/card1.png")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Media(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    url = db.Column(db.String(255), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)


class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Integer, nullable=False)  # paise
    currency = db.Column(db.String(8), default='INR')
    status = db.Column(db.String(40), default='created')
    method = db.Column(db.String(40), default='upi')
    rzp_order_id = db.Column(db.String(80), default="")
    rzp_payment_id = db.Column(db.String(80), default="")
    rzp_signature = db.Column(db.String(120), default="")
    payload = db.Column(db.Text, default="")
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(160), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, default="")
    author = db.Column(db.String(120), default="Admin")
    tags = db.Column(db.String(200), default="")
    cover_image = db.Column(db.String(255), default="")
    published = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PageView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    path = db.Column(db.String(255), index=True)
    at = db.Column(db.DateTime, default=datetime.utcnow)


class Snippet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(200), unique=True, nullable=False)
    content = db.Column(db.Text, default="")
    description = db.Column(db.String(255), default="")
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Menu(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    items = db.relationship('MenuItem', backref='menu', lazy=True, order_by='MenuItem.order')


class MenuItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    menu_id = db.Column(db.Integer, db.ForeignKey('menu.id'), nullable=False)
    label = db.Column(db.String(160), nullable=False)
    url = db.Column(db.String(255), nullable=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=True)
    order = db.Column(db.Integer, default=0)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# --- Jinja helpers ---
@app.template_filter('loads')
def json_loads_filter(s):
    try:
        return json.loads(s) if isinstance(s, str) else (s or {})
    except Exception:
        return {}

@app.context_processor
def cards_resolver_proc():
    def cards_resolver(ids):
        if not ids: return []
        objs = {c.id: c for c in Card.query.filter(Card.id.in_(ids)).all()}
        return [objs[i] for i in ids if i in objs]
    def snippet(key, default_text=""):
        sn = Snippet.query.filter_by(key=key).first()
        if not sn:
            sn = Snippet(key=key, content=default_text)
            db.session.add(sn)
            db.session.commit()
        return sn.content or default_text
    def menu_items(name="main"):
        m = Menu.query.filter_by(name=name).first()
        return m.items if m else []
    return dict(cards_resolver=cards_resolver, snippet=snippet, menu_items=menu_items)


# ------------- Seed -------------
def get_settings():
    s = SiteSettings.query.first()
    if not s:
        s = SiteSettings()
        db.session.add(s)
        db.session.commit()
    return s


def seed_if_needed():
    if not User.query.filter_by(username='admin').first():
        db.session.add(User(username='admin', password_hash=generate_password_hash('admin'), role='admin'))
        db.session.add(User(username='editor', password_hash=generate_password_hash('editor'), role='editor'))
        db.session.add(User(username='viewer', password_hash=generate_password_hash('viewer'), role='viewer'))
        db.session.commit()

    if Theme.query.count() == 0:
        themes = [
            ("Aurora Teal", "#14b8a6", "#06b6d4", "#ffffff"),
            ("Sunset Punch", "#f97316", "#ef4444", "#ffffff"),
            ("Royal Bloom", "#8b5cf6", "#ec4899", "#ffffff"),
            ("Ocean Deep", "#0ea5e9", "#22d3ee", "#ffffff"),
            ("Emerald Mint", "#10b981", "#34d399", "#ffffff"),
        ]
        for name, g1, g2, text in themes:
            db.session.add(Theme(name=name, gradient_from=g1, gradient_to=g2, text_color=text))
        db.session.commit()
        s = get_settings()
        s.active_theme_id = Theme.query.first().id
        db.session.commit()

    if Page.query.count() == 0:
        home = Page(slug='home', title='Home', body='')
        about = Page(slug='about', title='About Us', body='<p>About section.</p>', meta_title='About Us', meta_description='About our organization')
        features = Page(slug='features', title='Features', body='', meta_title='Features', meta_description='All features')
        pricing = Page(slug='pricing', title='Pricing', body='', meta_title='Pricing', meta_description='Plans and pricing')
        contact = Page(slug='contact', title='Contact', body='<p>Email us: hello@example.com</p>', meta_title='Contact', meta_description='Contact information')
        db.session.add_all([home, about, features, pricing, contact])
        db.session.commit()

        if Card.query.count() == 0:
            cards = [
                ("Blazing Fast", "Optimized Flask + SQLite", "Get Started", "/page/features", "/static/img/card1.png"),
                ("Beautiful UI", "Modern gradients & responsive", "See Themes", "/admin/themes", "/static/img/card2.png"),
                ("Instant Deploy", "Docker + Gunicorn included", "Deploy", "/page/features", "/static/img/card3.png"),
                ("Accept Donations", "Razorpay & UPI", "Donate", "/donate", "/static/img/card4.png"),
            ]
            for t, st, cta, link, img in cards:
                db.session.add(Card(title=t, subtitle=st, cta_text=cta, cta_link=link, image_url=img))
            db.session.commit()

        home_page = Page.query.filter_by(slug='home').first()
        first_cards = [c.id for c in Card.query.limit(3).all()]
        home_hero = PageSection(page_id=home_page.id, type='hero', order=0, title='NovaCMS Ultimate',
                                content_json=json.dumps({"subtitle":"Build. Edit. Animate. Accept Payments.","image":"/static/img/hero1.png","cta_text":"Donate","cta_link":"/donate","variant":"right-image","title_size":"text-3xl","text_size":"text-md","image_aspect":"16:9","anim":{"type":"fade","delay":0,"duration":1000}}))
        home_cards = PageSection(page_id=home_page.id, type='cards', order=1, title='Highlights',
                                 content_json=json.dumps({"card_ids": first_cards, "layout":"grid-3","image_aspect":"16:9","title_size":"text-xl","card_title_size":"text-lg","card_text_size":"text-md","anim":{"type":"fade-up","delay":100,"duration":1000}}))
        db.session.add_all([home_hero, home_cards])
        db.session.commit()

    if Post.query.count() == 0:
        posts = [
            ("hello-world", "Hello World", "<p>Welcome to the blog module.</p>", "Admin", "intro,news"),
            ("pagebuilder-pro", "Introducing PageBuilder", "<p>Place <strong>cards anywhere</strong> on any page.</p>", "Admin", "pagebuilder,guide"),
            ("themes-live", "Live Theme Editor", "<p>Tweak gradients and preview instantly.</p>", "Admin", "themes,design"),
        ]
        for slug, title, body, author, tags in posts:
            db.session.add(Post(slug=slug, title=title, body=body, author=author, tags=tags, cover_image="/static/img/hero2.png"))
        db.session.commit()

    if Menu.query.filter_by(name='main').first() is None:
        m = Menu(name='main')
        db.session.add(m); db.session.commit()
        items = [
            ("Home", "/", None, 0),
            ("About", None, Page.query.filter_by(slug='about').first().id, 1),
            ("Features", None, Page.query.filter_by(slug='features').first().id, 2),
            ("Blog", "/blog", None, 3),
            ("Donate", "/donate", None, 4),
        ]
        for label, url, page_id, order in items:
            db.session.add(MenuItem(menu_id=m.id, label=label, url=url, page_id=page_id, order=order))
        db.session.commit()

    defaults = {
        "home.kicker": "Modern Flask CMS",
        "home.h1": "Build. Edit. Animate. Accept Payments.",
        "home.lead": "Edit pages, cards, themes & payments from a friendly admin. Add animations, size and crop images easily.",
        "home.cta_primary": "Donate Now",
        "home.cta_admin": "Admin",
        "home.highlights": "Highlights",
        "donate.title": "Support our work",
        "donate.lead": "Choose an amount and pay securely. Razorpay (if enabled) or direct UPI QR works in any UPI app.",
        "donate.upiqr.label": "UPI QR (works without Razorpay)",
        "donate.tip": "Tip: the QR updates automatically when you change the amount.",
        "donate.rzp.button": "Pay with Razorpay",
        "donate.rzp.sub": "Covers UPI, Cards, Netbanking, Wallets",
        "donate.upi.open": "Open in UPI App",
        "donate.amount.label": "Amount (INR)",
        "donate.rzp.missing": "Razorpay not configured. Use UPI QR below.",
        "cards.section.tagline": "Cards can be placed anywhere",
        "blog.title": "Blog",
        "blog.read_more": "Read more",
        "blog.back": "← Back to Blog",
        "site.logo_url": "/static/img/favicon.svg"
    }
    for k, v in defaults.items():
        if not Snippet.query.filter_by(key=k).first():
            db.session.add(Snippet(key=k, content=v))
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_if_needed()


# ------------- Template globals -------------
@app.context_processor
def inject_globals():
    main_menu = Menu.query.filter_by(name='main').first()
    items = main_menu.items if main_menu else []
    return dict(
        settings=get_settings(),
        datetime=datetime,
        now=datetime.utcnow(),
        nav_menu_items=items,
        pages_all=Page.query.order_by(Page.title.asc()).all()
    )


# ------------- Analytics (Page Views) -------------
@app.before_request
def track_pageview():
    if request.method != "GET":
        return
    p = request.path
    if p.startswith("/admin") or p.startswith("/static") or p.startswith("/api") or p in ("/favicon.ico","/robots.txt","/sitemap.xml","/blog/feed.xml"):
        return
    try:
        db.session.add(PageView(path=p, at=datetime.utcnow()))
        db.session.commit()
    except Exception:
        db.session.rollback()


# ------------- Public Routes -------------
@app.route('/')
def home():
    p = Page.query.filter_by(slug='home').first()
    if p and p.sections:
        return render_template('page_builder.html', page=p, meta_title=p.meta_title or p.title, meta_description=p.meta_description or get_settings().tagline)
    cards = Card.query.order_by(Card.id.asc()).all()
    return render_template('home.html', cards=cards, meta_title=get_settings().tagline, meta_description=get_settings().tagline)

@app.route('/page/<slug>')
def page(slug):
    p = Page.query.filter_by(slug=slug).first_or_404()
    return render_template('page_builder.html', page=p, meta_title=p.meta_title or p.title, meta_description=p.meta_description or get_settings().tagline)

# Blog
@app.route('/blog')
def blog_index():
    posts = Post.query.filter_by(published=True).order_by(Post.created_at.desc()).all()
    return render_template('blog/index.html', posts=posts, meta_title="Blog", meta_description="Latest posts")

@app.route('/blog/<slug>')
def blog_post(slug):
    post = Post.query.filter_by(slug=slug, published=True).first_or_404()
    return render_template('blog/post.html', post=post, meta_title=post.title, meta_description=(post.body or "")[:150])

# Donate (public)
@app.route('/donate')
def donate():
    return render_template('donate.html', meta_title="Donate", meta_description="Support our work")

@app.get('/favicon.ico')
def favicon():
    return send_file(os.path.join('static', 'img', 'favicon.svg'), mimetype='image/svg+xml')


# --- SEO: robots, sitemap, RSS feed ---
@app.get('/robots.txt')
def robots():
    lines = [
        "User-agent: *",
        "Allow: /",
        "Sitemap: /sitemap.xml"
    ]
    return Response("\\n".join(lines), mimetype="text/plain")

@app.get('/sitemap.xml')
def sitemap():
    base = request.url_root.rstrip('/')
    urls = [f"{base}/", f"{base}/donate", f"{base}/blog"]
    urls += [f"{base}/page/{p.slug}" for p in Page.query.all()]
    urls += [f"{base}/blog/{post.slug}" for post in Post.query.filter_by(published=True).all()]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        xml.append(f"<url><loc>{u}</loc></url>")
    xml.append("</urlset>")
    return Response("\\n".join(xml), mimetype="application/xml")

@app.get('/blog/feed.xml')
def blog_feed():
    base = request.url_root.rstrip('/')
    posts = Post.query.filter_by(published=True).order_by(Post.created_at.desc()).limit(20).all()
    items = []
    for p in posts:
        items.append(f"<item><title>{p.title}</title><link>{base}/blog/{p.slug}</link><description><![CDATA[{(p.body or '')}]]></description></item>")
    rss = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0"><channel>',
        f"<title>{get_settings().site_name} Blog</title>",
        f"<link>{base}/blog</link>",
        f"<description>Updates from {get_settings().site_name}</description>",
        *items,
        "</channel></rss>"
    ]
    return Response("\\n".join(rss), mimetype="application/rss+xml")


# --- Dynamic UPI QR ---
@app.get('/upi/qr.png')
def upi_qr():
    s = get_settings()
    if not s.upi_id:
        abort(400, "UPI ID not configured. Set it in Admin > Settings.")
    amount = request.args.get('amount', default=0, type=float)
    upi = f"upi://pay?pa={s.upi_id}&pn={quote(s.upi_name or 'Donation')}&cu=INR&tn=Donation"
    if amount and amount > 0:
        upi += f"&am={amount:.2f}"
    img = qrcode.make(upi)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')


# --- Razorpay API ---
@app.post('/api/razorpay/create_order')
def rzp_create_order():
    s = get_settings()
    key_id = (s.rzp_key_id or os.getenv('RAZORPAY_KEY_ID') or "").strip()
    key_secret = (s.rzp_key_secret or os.getenv('RAZORPAY_KEY_SECRET') or "").strip()

    data = request.get_json(silent=True) or {}
    amount_rupees = float(data.get('amount', 0))
    if amount_rupees <= 0:
        return jsonify({"ok": False, "message": "Amount must be greater than 0"}), 400

    amount_paise = int(round(amount_rupees * 100))

    if not key_id or not key_secret or not razorpay:
        return jsonify({"ok": False, "enabled": False, "message": "Razorpay not configured. Use UPI QR fallback."}), 400

    try:
        client = razorpay.Client(auth=(key_id, key_secret))
        order = client.order.create({
            "amount": amount_paise,
            "currency": "INR",
            "payment_capture": 1,
            "notes": {"purpose": "donation"}
        })
        p = Payment(amount=amount_paise, currency='INR', status='created', method='razorpay', rzp_order_id=order.get('id'))
        db.session.add(p)
        db.session.commit()
        return jsonify({"ok": True, "order_id": order.get('id'), "amount": amount_paise, "currency": "INR", "key_id": key_id})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.post('/api/razorpay/verify')
def rzp_verify():
    s = get_settings()
    key_secret = (s.rzp_key_secret or os.getenv('RAZORPAY_KEY_SECRET') or "").strip()

    data = request.get_json(silent=True) or request.form or {}
    r_payment_id = data.get('razorpay_payment_id')
    r_order_id = data.get('razorpay_order_id')
    r_signature = data.get('razorpay_signature')

    if not key_secret:
        return jsonify({"ok": False, "message": "Razorpay secret unavailable"}), 400

    if not (r_payment_id and r_order_id and r_signature):
        return jsonify({"ok": False, "message": "Missing verification fields"}), 400

    body = f"{r_order_id}|{r_payment_id}".encode()
    expected = hmac.new(key_secret.encode(), body, hashlib.sha256).hexdigest()
    ok = hmac.compare_digest(expected, r_signature)

    payment = Payment.query.filter_by(rzp_order_id=r_order_id).first()
    if payment:
        payment.rzp_payment_id = r_payment_id
        payment.rzp_signature = r_signature
        payment.status = 'verified' if ok else 'failed'
        payment.verified = bool(ok)
        payment.updated_at = datetime.utcnow()
        payment.payload = json.dumps({"verify_payload": data})
        db.session.commit()

    return jsonify({"ok": ok})


# ------------- RBAC -------------
def require_role(*roles):
    def deco(fn):
        from functools import wraps
        @wraps(fn)
        def inner(*a, **k):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if current_user.role not in roles and current_user.role != 'admin':
                flash("Insufficient permissions", "danger")
                return redirect(url_for('admin_dashboard'))
            return fn(*a, **k)
        return inner
    return deco


# ------------- Admin Auth -------------
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        u = User.query.filter_by(username=username).first()
        if u and check_password_hash(u.password_hash, password):
            login_user(u)
            return redirect(url_for('admin_dashboard'))
        flash("Invalid credentials", "danger")
    return render_template('admin/login.html')


@app.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    return redirect(url_for('admin_login'))


# ------------- Admin: Dashboard & Analytics -------------
@app.route('/admin')
@login_required
def admin_dashboard():
    page_count = Page.query.count()
    card_count = Card.query.count()
    pay_count = Payment.query.count()
    post_count = Post.query.count()
    snippet_count = Snippet.query.count()
    return render_template('admin/dashboard.html',
                           page_count=page_count, card_count=card_count, pay_count=pay_count,
                           post_count=post_count, snippet_count=snippet_count)


@app.route('/admin/analytics')
@login_required
def admin_analytics():
    since = datetime.utcnow() - timedelta(days=13)
    rows = PageView.query.filter(PageView.at >= since).all()
    day_counts = defaultdict(int)
    path_counts = defaultdict(int)
    for r in rows:
        day = r.at.strftime("%Y-%m-%d")
        day_counts[day] += 1
        path_counts[r.path] += 1
    labels, series = [], []
    for i in range(14):
        d = (since + timedelta(days=i)).strftime("%Y-%m-%d")
        labels.append(d)
        series.append(day_counts.get(d, 0))
    top_paths = sorted(path_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    return render_template('admin/analytics.html', labels=labels, series=series, top_paths=top_paths)


# ------------- Admin: Snippets -------------
@app.route('/admin/snippets')
@login_required
def admin_snippets_list():
    q = request.args.get('q', '').strip()
    base = Snippet.query
    if q:
        base = base.filter(Snippet.key.contains(q) | Snippet.content.contains(q))
    snippets = base.order_by(Snippet.key.asc()).all()
    return render_template('admin/snippets_list.html', snippets=snippets, q=q)

@app.route('/admin/snippets/new', methods=['GET','POST'])
@login_required
def admin_snippets_new():
    if request.method == 'POST':
        key = request.form.get('key','').strip()
        content = request.form.get('content','')
        desc = request.form.get('description','')
        if not key:
            flash("Key is required", "danger"); return redirect(url_for('admin_snippets_new'))
        if Snippet.query.filter_by(key=key).first():
            flash("Key already exists", "danger"); return redirect(url_for('admin_snippets_new'))
        db.session.add(Snippet(key=key, content=content, description=desc)); db.session.commit()
        flash("Snippet created", "success"); return redirect(url_for('admin_snippets_list'))
    return render_template('admin/snippets_edit.html', snip=None)

@app.route('/admin/snippets/<int:sid>/edit', methods=['GET','POST'])
@login_required
def admin_snippets_edit(sid):
    sn = Snippet.query.get_or_404(sid)
    if request.method == 'POST':
        sn.key = request.form.get('key', sn.key).strip()
        sn.content = request.form.get('content', sn.content)
        sn.description = request.form.get('description', sn.description)
        db.session.commit()
        flash("Snippet saved", "success"); return redirect(url_for('admin_snippets_list'))
    return render_template('admin/snippets_edit.html', snip=sn)

@app.post('/admin/snippets/<int:sid>/delete')
@login_required
@require_role('admin')
def admin_snippets_delete(sid):
    sn = Snippet.query.get_or_404(sid)
    db.session.delete(sn); db.session.commit()
    flash("Snippet deleted", "success"); return redirect(url_for('admin_snippets_list'))


# ------------- Admin: Menu Manager -------------
@app.route('/admin/menus')
@login_required
def admin_menus_list():
    menus = Menu.query.order_by(Menu.name.asc()).all()
    return render_template('admin/menus_list.html', menus=menus)

@app.route('/admin/menus/<int:mid>', methods=['GET','POST'])
@login_required
def admin_menu_detail(mid):
    m = Menu.query.get_or_404(mid)
    if request.method == 'POST':
        label = request.form.get('label','').strip()
        url = request.form.get('url','').strip() or None
        page_id = request.form.get('page_id')
        page_id = int(page_id) if page_id else None
        max_order = (m.items[-1].order + 1) if m.items else 0
        db.session.add(MenuItem(menu_id=m.id, label=label or 'Item', url=url, page_id=page_id, order=max_order))
        db.session.commit()
        return redirect(url_for('admin_menu_detail', mid=mid))
    return render_template('admin/menu_detail.html', menu=m, pages=Page.query.order_by(Page.title.asc()).all())

@app.post('/admin/menus/<int:mid>/reorder')
@login_required
def admin_menu_reorder(mid):
    m = Menu.query.get_or_404(mid)
    data = request.get_json(silent=True) or {}
    ids = data.get('ids', [])
    for idx, iid in enumerate(ids):
        it = MenuItem.query.get(int(iid))
        if it and it.menu_id == m.id:
            it.order = idx
    db.session.commit()
    return jsonify({"ok": True})

@app.post('/admin/menuitem/<int:iid>/delete')
@login_required
def admin_menuitem_delete(iid):
    it = MenuItem.query.get_or_404(iid)
    mid = it.menu_id
    db.session.delete(it); db.session.commit()
    return redirect(url_for('admin_menu_detail', mid=mid))


# ------------- Admin: Pages & Sections -------------
@app.route('/admin/pages')
@login_required
def admin_pages_list():
    pages = Page.query.order_by(Page.id.desc()).all()
    return render_template('admin/pages_list.html', pages=pages)

@app.route('/admin/pages/new', methods=['GET', 'POST'])
@login_required
def admin_pages_new():
    if request.method == 'POST':
        slug = request.form.get('slug', '').strip().lower().replace(' ', '-')
        title = request.form.get('title', '').strip()
        if not slug or not title:
            flash("Slug and title are required", "danger")
            return redirect(url_for('admin_pages_new'))
        if Page.query.filter_by(slug=slug).first():
            flash("Slug already exists", "danger"); return redirect(url_for('admin_pages_new'))
        p = Page(slug=slug, title=title, body=request.form.get('body', ''),
                 meta_title=request.form.get('meta_title', title),
                 meta_description=request.form.get('meta_description', ''),
                 hero_image=request.form.get('hero_image', ''))
        db.session.add(p); db.session.commit()
        flash("Page created", "success"); return redirect(url_for('admin_pages_list'))
    return render_template('admin/pages_edit.html', page=None)

@app.route('/admin/pages/<int:pid>/edit', methods=['GET', 'POST'])
@login_required
def admin_pages_edit(pid):
    p = Page.query.get_or_404(pid)
    if request.method == 'POST':
        p.slug = request.form.get('slug', p.slug).strip().lower().replace(' ', '-')
        p.title = request.form.get('title', p.title).strip()
        p.body = request.form.get('body', p.body)
        p.meta_title = request.form.get('meta_title', p.meta_title)
        p.meta_description = request.form.get('meta_description', p.meta_description)
        p.hero_image = request.form.get('hero_image', p.hero_image)
        db.session.commit(); flash("Page updated","success"); return redirect(url_for('admin_pages_list'))
    return render_template('admin/pages_edit.html', page=p)

@app.post('/admin/pages/<int:pid>/delete')
@login_required
@require_role('admin')
def admin_pages_delete(pid):
    p = Page.query.get_or_404(pid)
    db.session.delete(p); db.session.commit()
    flash("Page deleted", "success"); return redirect(url_for('admin_pages_list'))

# Sections
@app.route('/admin/pages/<int:pid>/sections')
@login_required
def admin_sections_list(pid):
    p = Page.query.get_or_404(pid)
    sections = PageSection.query.filter_by(page_id=pid).order_by(PageSection.order.asc()).all()
    return render_template('admin/sections_list.html', page=p, sections=sections)

@app.post('/admin/pages/<int:pid>/sections/reorder')
@login_required
def admin_sections_reorder(pid):
    p = Page.query.get_or_404(pid)
    ids = (request.get_json(silent=True) or {}).get('ids', [])
    for idx, sid in enumerate(ids):
        s = PageSection.query.get(int(sid))
        if s and s.page_id == p.id:
            s.order = idx
    db.session.commit()
    return jsonify({"ok": True})

@app.route('/admin/pages/<int:pid>/sections/new', methods=['GET', 'POST'])
@login_required
def admin_sections_new(pid):
    p = Page.query.get_or_404(pid)
    if request.method == 'POST':
        stype = request.form.get('type', 'richtext')
        title = request.form.get('title', '')
        order = int(request.form.get('order', 0))
        content = {}
        if stype == 'richtext':
            content['html'] = request.form.get('html', '')
        elif stype == 'hero':
            content = {
                "subtitle": request.form.get('subtitle', ''),
                "image": request.form.get('image', ''),
                "cta_text": request.form.get('cta_text', 'Learn more'),
                "cta_link": request.form.get('cta_link', '/'),
                "variant": request.form.get('variant', 'left-image')
            }
        elif stype == 'cards':
            content['card_ids'] = [int(x) for x in request.form.getlist('card_ids')]
            content['layout'] = request.form.get('layout', 'grid-3')
        elif stype == 'gallery':
            images = [x.strip() for x in request.form.get('images', '').splitlines() if x.strip()]
            content['images'] = images
        elif stype == 'faq':
            pairs = []
            for line in request.form.get('faq_lines', '').splitlines():
                if '|' in line:
                    q, a = line.split('|', 1); pairs.append({"q": q.strip(), "a": a.strip()})
            content['items'] = pairs
        # Common design fields
        anim = {"type": request.form.get('anim_type',''), "delay": request.form.get('anim_delay',''), "duration": request.form.get('anim_duration','1000')}
        content['anim'] = anim
        for k in ['title_size','text_size','align','weight','image_aspect','layout','card_title_size','card_text_size','variant']:
            v = request.form.get(k)
            if v is not None and v != '': content[k] = v
        s = PageSection(page_id=p.id, type=stype, title=title, order=order, content_json=json.dumps(content))
        db.session.add(s); db.session.commit()
        flash("Section added", "success"); return redirect(url_for('admin_sections_list', pid=p.id))
    cards = Card.query.order_by(Card.id.asc()).all()
    return render_template('admin/sections_edit.html', page=p, section=None, cards=cards)

@app.route('/admin/sections/<int:sid>/edit', methods=['GET', 'POST'])
@login_required
def admin_sections_edit(sid):
    s = PageSection.query.get_or_404(sid); p = s.page
    if request.method == 'POST':
        s.title = request.form.get('title', s.title)
        s.order = int(request.form.get('order', s.order))
        stype = s.type; content = {}
        if stype == 'richtext':
            content['html'] = request.form.get('html', '')
        elif stype == 'hero':
            content = {
                "subtitle": request.form.get('subtitle', ''),
                "image": request.form.get('image', ''),
                "cta_text": request.form.get('cta_text', 'Learn more'),
                "cta_link": request.form.get('cta_link', '/'),
                "variant": request.form.get('variant', 'left-image')
            }
        elif stype == 'cards':
            content['card_ids'] = [int(x) for x in request.form.getlist('card_ids')]
            content['layout'] = request.form.get('layout', 'grid-3')
        elif stype == 'gallery':
            images = [x.strip() for x in request.form.get('images', '').splitlines() if x.strip()]
            content['images'] = images
        elif stype == 'faq':
            pairs = []
            for line in request.form.get('faq_lines', '').splitlines():
                if '|' in line:
                    q, a = line.split('|', 1); pairs.append({"q": q.strip(), "a": a.strip()})
            content['items'] = pairs
        anim = {"type": request.form.get('anim_type',''), "delay": request.form.get('anim_delay',''), "duration": request.form.get('anim_duration','1000')}
        content['anim'] = anim
        for k in ['title_size','text_size','align','weight','image_aspect','layout','card_title_size','card_text_size','variant']:
            v = request.form.get(k)
            if v is not None and v != '': content[k] = v
        s.content_json = json.dumps(content); db.session.commit()
        flash("Section saved", "success"); return redirect(url_for('admin_sections_list', pid=p.id))
    cards = Card.query.order_by(Card.id.asc()).all()
    return render_template('admin/sections_edit.html', page=p, section=s, cards=cards)

@app.post('/admin/sections/<int:sid>/delete')
@login_required
def admin_sections_delete(sid):
    s = PageSection.query.get_or_404(sid); pid = s.page_id
    db.session.delete(s); db.session.commit()
    flash("Section deleted", "success"); return redirect(url_for('admin_sections_list', pid=pid))


# ------------- Admin: Cards -------------
@app.route('/admin/cards')
@login_required
def admin_cards_list():
    cards = Card.query.order_by(Card.id.desc()).all()
    return render_template('admin/cards_list.html', cards=cards)

@app.route('/admin/cards/new', methods=['GET', 'POST'])
@login_required
def admin_cards_new():
    if request.method == 'POST':
        c = Card(
            title=request.form.get('title','').strip(),
            subtitle=request.form.get('subtitle',''),
            cta_text=request.form.get('cta_text','Learn more'),
            cta_link=request.form.get('cta_link','/'),
            image_url=request.form.get('image_url','/static/img/card1.png'),
        )
        db.session.add(c); db.session.commit()
        flash("Card created", "success"); return redirect(url_for('admin_cards_list'))
    return render_template('admin/cards_edit.html', card=None)

@app.route('/admin/cards/<int:cid>/edit', methods=['GET', 'POST'])
@login_required
def admin_cards_edit(cid):
    c = Card.query.get_or_404(cid)
    if request.method == 'POST':
        c.title = request.form.get('title', c.title).strip()
        c.subtitle = request.form.get('subtitle', c.subtitle)
        c.cta_text = request.form.get('cta_text', c.cta_text)
        c.cta_link = request.form.get('cta_link', c.cta_link)
        c.image_url = request.form.get('image_url', c.image_url)
        db.session.commit(); flash("Card updated", "success"); return redirect(url_for('admin_cards_list'))
    return render_template('admin/cards_edit.html', card=c)

@app.post('/admin/cards/<int:cid>/delete')
@login_required
@require_role('admin')
def admin_cards_delete(cid):
    c = Card.query.get_or_404(cid)
    db.session.delete(c); db.session.commit()
    flash("Card deleted", "success"); return redirect(url_for('admin_cards_list'))


# ------------- Admin: Blog -------------
@app.route('/admin/posts')
@login_required
def admin_posts_list():
    posts = Post.query.order_by(Post.id.desc()).all()
    return render_template('admin/posts_list.html', posts=posts)

@app.route('/admin/posts/new', methods=['GET', 'POST'])
@login_required
def admin_posts_new():
    if request.method == 'POST':
        slug = request.form.get('slug', '').strip().lower().replace(' ', '-')
        title = request.form.get('title', '').strip()
        if not slug or not title:
            flash("Slug and title required", "danger"); return redirect(url_for('admin_posts_new'))
        if Post.query.filter_by(slug=slug).first():
            flash("Slug exists", "danger"); return redirect(url_for('admin_posts_new'))
        post = Post(
            slug=slug, title=title,
            body=request.form.get('body',''),
            author=request.form.get('author','Admin'),
            tags=request.form.get('tags',''),
            cover_image=request.form.get('cover_image','/static/img/hero2.png'),
            published=bool(request.form.get('published','1') == '1')
        )
        db.session.add(post); db.session.commit()
        flash("Post created", "success"); return redirect(url_for('admin_posts_list'))
    return render_template('admin/posts_edit.html', post=None)

@app.route('/admin/posts/<int:pid>/edit', methods=['GET', 'POST'])
@login_required
def admin_posts_edit(pid):
    post = Post.query.get_or_404(pid)
    if request.method == 'POST':
        post.slug = request.form.get('slug', post.slug).strip().lower().replace(' ', '-')
        post.title = request.form.get('title', post.title).strip()
        post.body = request.form.get('body', post.body)
        post.author = request.form.get('author', post.author)
        post.tags = request.form.get('tags', post.tags)
        post.cover_image = request.form.get('cover_image', post.cover_image)
        post.published = bool(request.form.get('published','1') == '1')
        db.session.commit(); flash("Post updated", "success"); return redirect(url_for('admin_posts_list'))
    return render_template('admin/posts_edit.html', post=post)

@app.post('/admin/posts/<int:pid>/delete')
@login_required
@require_role('admin')
def admin_posts_delete(pid):
    post = Post.query.get_or_404(pid)
    db.session.delete(post); db.session.commit()
    flash("Post deleted", "success"); return redirect(url_for('admin_posts_list'))


# ------------- Admin: Themes & Settings -------------
@app.route('/admin/themes')
@login_required
def admin_themes_list():
    themes = Theme.query.order_by(Theme.id.asc()).all()
    s = get_settings()
    return render_template('admin/themes_list.html', themes=themes, settings=s)

@app.route('/admin/themes/new', methods=['GET', 'POST'])
@login_required
def admin_themes_new():
    if request.method == 'POST':
        t = Theme(
            name=request.form.get('name','Custom Theme'),
            gradient_from=request.form.get('gradient_from','#14b8a6'),
            gradient_to=request.form.get('gradient_to','#06b6d4'),
            text_color=request.form.get('text_color','#ffffff'),
            tokens_json=json.dumps({
                "radius": request.form.get('radius','1rem'),
                "shadow": request.form.get('shadow','0 4px 20px rgba(0,0,0,.08)'),
                "content_width": request.form.get('content_width','1100px')
            })
        )
        db.session.add(t); db.session.commit()
        flash("Theme created", "success"); return redirect(url_for('admin_themes_list'))
    return render_template('admin/themes_edit.html', theme=None, live_preview=True)

@app.route('/admin/themes/<int:tid>/edit', methods=['GET', 'POST'])
@login_required
def admin_themes_edit(tid):
    t = Theme.query.get_or_404(tid)
    tokens = json.loads(t.tokens_json or "{}")
    if request.method == 'POST':
        t.name = request.form.get('name', t.name)
        t.gradient_from = request.form.get('gradient_from', t.gradient_from)
        t.gradient_to = request.form.get('gradient_to', t.gradient_to)
        t.text_color = request.form.get('text_color', t.text_color)
        tokens['radius'] = request.form.get('radius', tokens.get('radius','1rem'))
        tokens['shadow'] = request.form.get('shadow', tokens.get('shadow','0 4px 20px rgba(0,0,0,.08)'))
        tokens['content_width'] = request.form.get('content_width', tokens.get('content_width','1100px'))
        t.tokens_json = json.dumps(tokens)
        db.session.commit(); flash("Theme updated", "success"); return redirect(url_for('admin_themes_list'))
    return render_template('admin/themes_edit.html', theme=t, live_preview=True, tokens=tokens)

@app.post('/admin/themes/<int:tid>/delete')
@login_required
@require_role('admin')
def admin_themes_delete(tid):
    t = Theme.query.get_or_404(tid)
    db.session.delete(t); db.session.commit()
    flash("Theme deleted", "success"); return redirect(url_for('admin_themes_list'))

@app.post('/admin/themes/<int:tid>/activate')
@login_required
def admin_themes_activate(tid):
    s = get_settings(); t = Theme.query.get_or_404(tid)
    s.active_theme_id = t.id; db.session.commit()
    flash(f"Activated theme: {t.name}", "success"); return redirect(url_for('admin_themes_list'))

@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
@require_role('admin','editor')
def admin_settings():
    s = get_settings()
    if request.method == 'POST':
        s.site_name = request.form.get('site_name', s.site_name)
        s.tagline = request.form.get('tagline', s.tagline)
        s.footer_text = request.form.get('footer_text', s.footer_text)
        s.upi_id = request.form.get('upi_id', s.upi_id)
        s.upi_name = request.form.get('upi_name', s.upi_name)
        s.rzp_key_id = request.form.get('rzp_key_id', s.rzp_key_id)
        s.rzp_key_secret = request.form.get('rzp_key_secret', s.rzp_key_secret)
        db.session.commit(); flash("Settings saved", "success"); return redirect(url_for('admin_settings'))
    return render_template('admin/settings.html', s=s)


# ------------- Admin: Media + Cropping -------------
ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'svg', 'webp'}
def allowed_file(filename): return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT

@app.route('/admin/media', methods=['GET', 'POST'])
@login_required
def admin_media():
    if request.method == 'POST':
        f = request.files.get('file')
        if not f or f.filename == '': flash("No file selected", "danger"); return redirect(url_for('admin_media'))
        if not allowed_file(f.filename): flash("Unsupported file type", "danger"); return redirect(url_for('admin_media'))
        filename = secure_filename(f.filename); save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        f.save(save_path); m = Media(filename=filename, url=f"/static/uploads/{filename}")
        db.session.add(m); db.session.commit(); flash("Uploaded", "success"); return redirect(url_for('admin_media'))
    media_list = Media.query.order_by(Media.id.desc()).all()
    return render_template('admin/media.html', media_list=media_list)

@app.route('/admin/media/crop/<int:mid>', methods=['GET', 'POST'])
@login_required
def admin_media_crop(mid):
    m = Media.query.get_or_404(mid)
    if request.method == 'POST':
        try:
            x = float(request.form.get('x', 0))
            y = float(request.form.get('y', 0))
            w = float(request.form.get('width', 0))
            h = float(request.form.get('height', 0))
            target_w = int(request.form.get('target_w', 0) or 0)
            target_h = int(request.form.get('target_h', 0) or 0)
            src_path = os.path.join(app.static_folder, 'uploads', m.filename)
            im = Image.open(src_path).convert('RGBA')
            crop_box = (int(x), int(y), int(x+w), int(y+h)) if w and h else (0,0,im.width, im.height)
            cropped = im.crop(crop_box)
            if target_w and target_h:
                cropped = cropped.resize((target_w, target_h), Image.LANCZOS)
            cropped_dir = os.path.join(app.static_folder, 'uploads', 'cropped')
            os.makedirs(cropped_dir, exist_ok=True)
            base, ext = os.path.splitext(m.filename)
            new_name = f"{base}_crop_{int(datetime.utcnow().timestamp())}{ext or '.png'}"
            save_path = os.path.join(cropped_dir, new_name)
            cropped.convert('RGB').save(save_path)
            new_url = f"/static/uploads/cropped/{new_name}"
            db.session.add(Media(filename=os.path.join('cropped', new_name), url=new_url))
            db.session.commit()
            flash("Image cropped & saved", "success")
            return redirect(url_for('admin_media'))
        except Exception as e:
            flash(f"Crop failed: {e}", "danger")
            return redirect(url_for('admin_media_crop', mid=mid))
    return render_template('admin/media_crop.html', media=m)

@app.post('/admin/media/<int:mid>/delete')
@login_required
def admin_media_delete(mid):
    m = Media.query.get_or_404(mid); file_path = os.path.join(app.config['UPLOAD_FOLDER'], m.filename)
    if os.path.exists(file_path):
        try: os.remove(file_path)
        except Exception: pass
    db.session.delete(m); db.session.commit(); flash("Deleted", "success"); return redirect(url_for('admin_media'))


# ------------- Admin: Donations -------------
@app.route('/admin/donations')
@login_required
def admin_donations():
    payments = Payment.query.order_by(Payment.id.desc()).all()
    return render_template('admin/donations.html', payments=payments)


# ------------- Run -------------
if __name__ == '__main__':
    port = int(os.getenv("PORT", 8000))
    app.run(host='0.0.0.0', port=port, debug=os.getenv('FLASK_DEBUG', '0') == '1')
