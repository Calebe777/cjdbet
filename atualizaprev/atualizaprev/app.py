from flask import (Flask, render_template, request, redirect, url_for,
                   flash, session, jsonify, send_from_directory, Response)
from flask_sqlalchemy import SQLAlchemy
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timedelta
from functools import wraps
from slugify import slugify
import os, requests, hashlib, base64, uuid, json, re, imaplib, email
from email.header import decode_header
import html as html_mod
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "troque-por-uma-chave-secreta-forte")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///atualizaprev.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.path.join(os.path.dirname(__file__), "uploads")
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

AC_URL  = os.environ.get("AC_URL", "")
AC_KEY  = os.environ.get("AC_KEY", "")
AC_LIST = os.environ.get("AC_LIST", "1")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
IMAP_HOST   = os.environ.get("IMAP_HOST", "imap.gmail.com")
IMAP_PORT   = int(os.environ.get("IMAP_PORT", "993"))
IMAP_USER   = os.environ.get("IMAP_USER", "")
IMAP_PASS   = os.environ.get("IMAP_PASS", "")
IMAP_FOLDER = os.environ.get("IMAP_FOLDER", "INBOX")
PUBLISH_DELAY_DAYS = int(os.environ.get("PUBLISH_DELAY_DAYS", "3"))

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "admin_login"
login_manager.login_message = "Por favor, faça login para acessar esta página."
login_manager.login_message_category = "error"

class Subscriber(db.Model):
    id               = db.Column(db.Integer, primary_key=True)
    email            = db.Column(db.String(200), unique=True, nullable=False)
    name             = db.Column(db.String(200))
    age              = db.Column(db.String(10))
    gender           = db.Column(db.String(20))
    whatsapp         = db.Column(db.String(30))
    source           = db.Column(db.String(50))
    has_office       = db.Column(db.String(5))
    years_law        = db.Column(db.String(30))
    area             = db.Column(db.String(200))
    is_student       = db.Column(db.String(5))
    difficulty       = db.Column(db.Text)
    content_interests= db.Column(db.Text)
    has_digital_biz  = db.Column(db.String(5))
    ac_contact_id    = db.Column(db.String(50))
    confirmed        = db.Column(db.Boolean, default=False)
    survey_done      = db.Column(db.Boolean, default=False)
    created_at       = db.Column(db.DateTime, default=datetime.utcnow)

class Post(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    title      = db.Column(db.String(500), nullable=False)
    slug       = db.Column(db.String(500), unique=True, nullable=False)
    content    = db.Column(db.Text, nullable=False)
    excerpt    = db.Column(db.Text)
    cover_url  = db.Column(db.String(500))
    author     = db.Column(db.String(200), default="Victor Carvalho")
    published  = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Admin(UserMixin, db.Model):
    id       = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return Admin.query.get(int(user_id))

class EmailQueue(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    subject      = db.Column(db.String(500), nullable=False)
    raw_body     = db.Column(db.Text, nullable=False)
    sender       = db.Column(db.String(200))
    received_at  = db.Column(db.DateTime, default=datetime.utcnow)
    publish_after= db.Column(db.DateTime, nullable=False)
    status       = db.Column(db.String(30), default="pending")
    error_msg    = db.Column(db.Text)
    post_id      = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=True)
    post         = db.relationship("Post", backref="queue_entry")

with app.app_context():
    db.create_all()
    adm = Admin.query.first()
    if not adm:
        pw = generate_password_hash("admin123")
        db.session.add(Admin(username="admin", password=pw))
        db.session.commit()
    else:
        # Legacy SHA256 migration
        if len(adm.password) == 64 and all(c in "0123456789abcdefABCDEF" for c in adm.password):
            adm.password = generate_password_hash("admin123")
            db.session.commit()
            app.logger.info("Admin password reset to 'admin123' for secure hashing.")

def add_to_activecampaign(email_addr, name, extra_fields=None):
    if not AC_URL or not AC_KEY:
        return None
    headers = {"Api-Token": AC_KEY, "Content-Type": "application/json"}
    parts = (name or "").split()
    payload = {"contact": {"email": email_addr,
        "firstName": parts[0] if parts else "",
        "lastName": " ".join(parts[1:]), "fieldValues": []}}
    if extra_fields:
        for fid, val in extra_fields.items():
            payload["contact"]["fieldValues"].append({"field": str(fid), "value": str(val)})
    try:
        r = requests.post(f"{AC_URL}/api/3/contacts", json=payload, headers=headers, timeout=10)
        cid = r.json().get("contact", {}).get("id")
        if cid:
            requests.post(f"{AC_URL}/api/3/contactLists", json={
                "contactList": {"list": AC_LIST, "contact": cid, "status": 1}
            }, headers=headers, timeout=10)
        return cid
    except Exception:
        return None

def make_slug(title):
    base = slugify(title, allow_unicode=False)
    slug, n = base, 1
    while Post.query.filter_by(slug=slug).first():
        slug = f"{base}-{n}"; n += 1
    return slug

def _decode_header_value(value):
    parts = decode_header(value or "")
    result = []
    for raw, enc in parts:
        if isinstance(raw, bytes):
            result.append(raw.decode(enc or "utf-8", errors="replace"))
        else:
            result.append(raw)
    return " ".join(result)

def _extract_text(msg):
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = str(part.get("Content-Disposition", ""))
            if ct == "text/plain" and "attachment" not in cd:
                charset = part.get_content_charset() or "utf-8"
                body = part.get_payload(decode=True).decode(charset, errors="replace")
                break
        if not body:
            for part in msg.walk():
                ct = part.get_content_type()
                cd = str(part.get("Content-Disposition", ""))
                if ct == "text/html" and "attachment" not in cd:
                    charset = part.get_content_charset() or "utf-8"
                    raw_html = part.get_payload(decode=True).decode(charset, errors="replace")
                    body = re.sub(r'<[^>]+>', ' ', raw_html)
                    body = html_mod.unescape(body)
                    break
    else:
        charset = msg.get_content_charset() or "utf-8"
        body = msg.get_payload(decode=True).decode(charset, errors="replace")
    body = re.sub(r'\r\n|\r', '\n', body)
    body = re.sub(r'\n{3,}', '\n\n', body)
    return body.strip()

def fetch_new_emails():
    if not IMAP_USER or not IMAP_PASS:
        app.logger.warning("[IMAP] Credenciais nao configuradas.")
        return
    try:
        mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        mail.login(IMAP_USER, IMAP_PASS)
        mail.select(IMAP_FOLDER)
        _, data = mail.search(None, "UNSEEN")
        uids = data[0].split()
        app.logger.info(f"[IMAP] {len(uids)} email(s) nao lido(s).")
        with app.app_context():
            for uid in uids:
                _, msg_data = mail.fetch(uid, "(RFC822)")
                raw = msg_data[0][1]
                msg = email.message_from_bytes(raw)
                subject = _decode_header_value(msg.get("Subject", "(sem assunto)"))
                sender  = _decode_header_value(msg.get("From", ""))
                body    = _extract_text(msg)
                if not body.strip():
                    continue

                # Ignore if not from the approved sender
                if "contato@acadiprev.com.br" not in sender.lower():
                    continue

                # Schedule for next Monday at 07:00 AM (BRT) -> 10:00 AM (UTC)
                now_utc = datetime.utcnow()
                days_ahead = 0 - now_utc.weekday() # 0 = Monday
                if days_ahead <= 0:
                    days_ahead += 7
                next_monday = now_utc + timedelta(days=days_ahead)
                publish_at = next_monday.replace(hour=10, minute=0, second=0, microsecond=0)

                entry = EmailQueue(subject=subject, raw_body=body,
                                   sender=sender, publish_after=publish_at, status="pending")
                db.session.add(entry)
                mail.store(uid, '+FLAGS', '\\Seen')
            db.session.commit()
        mail.logout()
    except Exception as e:
        app.logger.error(f"[IMAP] Erro: {e}")

def gemini_format_newsletter(subject, raw_body):
    system = """Voce e um editor de newsletter juridica especializado em Direito Previdenciario.
Recebers o assunto e corpo bruto de um email de newsletter.
1. Crie um TITULO impactante em caixa-alta (max 120 chars).
2. Crie um EXCERPT de 1-2 frases (max 200 chars).
3. Formate o CONTEUDO em HTML rico e limpo:
   - Paragrafos <p> bem estruturados
   - <h2> para subtitulos relevantes
   - <strong> para termos juridicos e destaques
   - <blockquote> para citacoes de decisoes ou leis
   - Listas <ul><li> quando houver itens enumerados
   - NAO incluir cabecalho/rodape de email, propagandas, links de descadastro
Responda APENAS com JSON valido (sem markdown, sem backticks):
{"title":"...","excerpt":"...","content_html":"..."}"""
    snippet = raw_body[:4000]

    if OPENROUTER_API_KEY:
        headers = {
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": "openai/gpt-4o-mini",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Assunto: {subject}\n\nCorpo:\n{snippet}"}
            ]
        }
        r = requests.post("https://openrouter.ai/api/v1/chat/completions", json=payload, headers=headers, timeout=40)
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"].strip()
        text = re.sub(r'^```json\s*|```$', '', text, flags=re.MULTILINE).strip()
        return json.loads(text)

    if not GEMINI_API_KEY:
        raise ValueError("Nenhuma chave configurada no .env")
    payload = {
        "contents": [{"parts": [{"text": f"Assunto: {subject}\n\nCorpo:\n{snippet}"}]}],
        "systemInstruction": {"parts": [{"text": system}]},
        "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.4,
                             "responseMimeType": "application/json"}
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
    r = requests.post(url, json=payload, timeout=30)
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    text = re.sub(r'^```json\s*|```$', '', text, flags=re.MULTILINE).strip()
    return json.loads(text)

def gemini_build_image_prompt(title, content_html):
    # Extract clean text: remove tags, HTML entities, and extra whitespace
    raw = re.sub(r'<[^>]+>', ' ', content_html)
    raw = re.sub(r'&[a-zA-Z]+;', ' ', raw)
    raw = re.sub(r'\s+', ' ', raw).strip()
    snippet = raw[:600]

    # Build the prompt directly with the post content
    direct_prompt = (
        f"{title}. {snippet}. "
        "Photorealistic, cinematic, 8K, ARRI Alexa, 85mm f/1.4 lens, "
        "dramatic natural lighting, no text, no words, award-winning photography."
    )
    return direct_prompt

def gemini_generate_image(image_prompt):
    """Generates image via OpenRouter — google/gemini-3.1-flash-image-preview (Nano Banana)."""
    import base64
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY não configurada. Configure em Admin > Chaves de API.")

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "google/gemini-3.1-flash-image-preview",
        "messages": [{"role": "user", "content": image_prompt}],
        "modalities": ["image", "text"]
    }
    r = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        json=payload, headers=headers, timeout=120
    )
    r.raise_for_status()
    data = r.json()

    msg = data["choices"][0]["message"]

    # Actual OpenRouter format: message.images[] with image_url containing data URI
    images = msg.get("images") or []
    for img in images:
        if img.get("type") == "image_url":
            data_uri = img["image_url"]["url"]          # "data:image/png;base64,..."
            b64 = data_uri.split(",", 1)[-1]
            return base64.b64decode(b64)

    # Fallback: content as a list of parts
    content = msg.get("content") or []
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image_url":
                data_uri = part["image_url"]["url"]
                b64 = data_uri.split(",", 1)[-1]
                return base64.b64decode(b64)

    raise ValueError("O modelo não retornou imagem. Verifique o prompt ou tente novamente.")








def save_image(image_bytes, ext="png"):
    filename = f"cover_{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    with open(filepath, "wb") as f:
        f.write(image_bytes)
    return f"/uploads/{filename}"

def process_email_queue():
    with app.app_context():
        now = datetime.utcnow()
        pending = EmailQueue.query.filter(
            EmailQueue.status == "pending",
            EmailQueue.publish_after <= now
        ).all()
        if not pending:
            return
        app.logger.info(f"[QUEUE] Processando {len(pending)} email(s).")
        for entry in pending:
            try:
                entry.status = "processing"
                db.session.commit()

                formatted    = gemini_format_newsletter(entry.subject, entry.raw_body)
                title        = formatted["title"]
                excerpt      = formatted.get("excerpt", "")
                content_html = formatted["content_html"]

                cover_url = None
                try:
                    img_prompt = gemini_build_image_prompt(title, content_html)
                    img_bytes  = gemini_generate_image(img_prompt)
                    cover_url  = save_image(img_bytes)
                except Exception as img_err:
                    app.logger.error(f"[QUEUE] Imagem falhou (post sem capa): {img_err}")

                post = Post(title=title, slug=make_slug(title), content=content_html,
                            excerpt=excerpt, cover_url=cover_url,
                            author="Victor Carvalho", published=True, created_at=datetime.utcnow())
                db.session.add(post)
                db.session.flush()

                entry.status  = "published"
                entry.post_id = post.id
                db.session.commit()
                app.logger.info(f"[QUEUE] Post #{post.id} publicado: '{title}'")

            except Exception as e:
                entry.status    = "error"
                entry.error_msg = str(e)
                db.session.commit()
                app.logger.error(f"[QUEUE] Erro em '{entry.subject}': {e}")

scheduler = BackgroundScheduler(timezone="America/Sao_Paulo")
# Check emails only on Fridays every 30 minutes
scheduler.add_job(fetch_new_emails,    "cron", day_of_week="fri", minute="0,30", id="fetch_emails",  replace_existing=True)
scheduler.add_job(process_email_queue, "interval", hours=1,    id="process_queue", replace_existing=True)
scheduler.start()

@app.route("/")
def index():
    posts = Post.query.filter_by(published=True).order_by(Post.created_at.desc()).limit(6).all()
    return render_template("index.html", posts=posts)

@app.route("/newsletter/posts")
def all_posts():
    page  = request.args.get("page", 1, type=int)
    posts = Post.query.filter_by(published=True).order_by(Post.created_at.desc()).paginate(page=page, per_page=9)
    return render_template("posts.html", posts=posts)

@app.route("/newsletter/<slug>")
def post_detail(slug):
    post    = Post.query.filter_by(slug=slug, published=True).first_or_404()
    related = Post.query.filter(Post.id != post.id, Post.published==True)\
                        .order_by(Post.created_at.desc()).limit(3).all()
    return render_template("post_detail.html", post=post, related=related)

@app.route("/cadastrar", methods=["POST"])
def cadastrar():
    email_addr = request.form.get("email", "").strip().lower()
    if not email_addr:
        flash("Informe um e-mail valido.", "error")
        return redirect(url_for("index"))
    existing = Subscriber.query.filter_by(email=email_addr).first()
    if existing:
        if existing.survey_done:
            flash("E-mail ja cadastrado!", "info")
            return redirect(url_for("index"))
        return redirect(url_for("survey", email=email_addr))
    db.session.add(Subscriber(email=email_addr))
    db.session.commit()
    return redirect(url_for("survey", email=email_addr))

@app.route("/pesquisa")
def survey():
    email_addr = request.args.get("email", "")
    if not email_addr:
        return redirect(url_for("index"))
    return render_template("survey.html", email=email_addr)

@app.route("/pesquisa/salvar", methods=["POST"])
def survey_save():
    email_addr = request.form.get("email", "").strip().lower()
    sub = Subscriber.query.filter_by(email=email_addr).first()
    if not sub:
        flash("E-mail nao encontrado.", "error")
        return redirect(url_for("index"))
    sub.name             = request.form.get("name", "")
    sub.age              = request.form.get("age", "")
    sub.gender           = request.form.get("gender", "")
    sub.whatsapp         = request.form.get("whatsapp", "")
    sub.source           = request.form.get("source", "")
    sub.has_office       = request.form.get("has_office", "")
    sub.years_law        = request.form.get("years_law", "")
    sub.area             = request.form.get("area", "")
    sub.is_student       = request.form.get("is_student", "")
    sub.difficulty       = request.form.get("difficulty", "")
    sub.content_interests= ", ".join(request.form.getlist("interests"))
    sub.has_digital_biz  = request.form.get("has_digital_biz", "")
    sub.survey_done      = True
    sub.confirmed        = True
    ac_id = add_to_activecampaign(sub.email, sub.name)
    if ac_id:
        sub.ac_contact_id = str(ac_id)
    db.session.commit()
    return redirect(url_for("obrigado"))

@app.route("/obrigado")
def obrigado():
    return render_template("obrigado.html")

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        u  = request.form.get("username")
        pw = request.form.get("password")
        adm = Admin.query.filter_by(username=u).first()
        
        if adm and check_password_hash(adm.password, pw):
            login_user(adm)
            next_page = request.args.get("next")
            return redirect(next_page or url_for("admin_dashboard"))
        flash("Usuario ou senha incorretos.", "error")
    return render_template("admin/login.html")

@app.route("/admin/logout")
@login_required
def admin_logout():
    logout_user()
    return redirect(url_for("admin_login"))

@app.route("/admin")
@login_required
def admin_dashboard():
    total_subs  = Subscriber.query.count()
    survey_done = Subscriber.query.filter_by(survey_done=True).count()
    total_posts = Post.query.count()
    recent_subs = Subscriber.query.order_by(Subscriber.created_at.desc()).limit(5).all()
    q_pending   = EmailQueue.query.filter_by(status="pending").count()
    q_error     = EmailQueue.query.filter_by(status="error").count()
    q_published = EmailQueue.query.filter_by(status="published").count()
    recent_queue= EmailQueue.query.order_by(EmailQueue.received_at.desc()).limit(5).all()
    return render_template("admin/dashboard.html",
        total_subs=total_subs, survey_done=survey_done,
        total_posts=total_posts, recent_subs=recent_subs,
        q_pending=q_pending, q_error=q_error, q_published=q_published,
        recent_queue=recent_queue)

@app.route("/admin/fila")
@login_required
def admin_queue():
    page   = request.args.get("page", 1, type=int)
    status = request.args.get("status", "")
    q      = EmailQueue.query
    if status:
        q = q.filter_by(status=status)
    entries = q.order_by(EmailQueue.received_at.desc()).paginate(page=page, per_page=20)
    return render_template("admin/queue.html", entries=entries, status_filter=status)

@app.route("/admin/fila/<int:entry_id>")
@login_required
def admin_queue_detail(entry_id):
    entry = EmailQueue.query.get_or_404(entry_id)
    return render_template("admin/queue_detail.html", entry=entry)

@app.route("/admin/fila/<int:entry_id>/reprocessar", methods=["POST"])
@login_required
def admin_queue_retry(entry_id):
    entry = EmailQueue.query.get_or_404(entry_id)
    entry.status    = "pending"
    entry.error_msg = None
    entry.publish_after = datetime.utcnow()
    db.session.commit()
    flash("Reprocessamento agendado.", "success")
    return redirect(url_for("admin_queue"))

@app.route("/admin/fila/<int:entry_id>/deletar", methods=["POST"])
@login_required
def admin_queue_delete(entry_id):
    entry = EmailQueue.query.get_or_404(entry_id)
    db.session.delete(entry)
    db.session.commit()
    flash("Entrada removida.", "info")
    return redirect(url_for("admin_queue"))

@app.route("/admin/fila/buscar-agora", methods=["POST"])
@login_required
def admin_fetch_now():
    try:
        fetch_new_emails()
        flash("Caixa verificada! Novos emails enfileirados.", "success")
    except Exception as e:
        flash(f"Erro: {e}", "error")
    return redirect(url_for("admin_queue"))

@app.route("/admin/fila/processar-agora", methods=["POST"])
@login_required
def admin_process_now():
    try:
        process_email_queue()
        flash("Fila processada!", "success")
    except Exception as e:
        flash(f"Erro: {e}", "error")
    return redirect(url_for("admin_queue"))

@app.route("/admin/posts")
@login_required
def admin_posts():
    posts = Post.query.order_by(Post.created_at.desc()).all()
    return render_template("admin/posts.html", posts=posts)

@app.route("/admin/posts/novo", methods=["GET", "POST"])
@login_required
def admin_post_new():
    if request.method == "POST":
        title     = request.form.get("title", "")
        content   = request.form.get("content", "")
        excerpt   = request.form.get("excerpt", "")
        cover     = request.form.get("cover_url", "")
        author    = request.form.get("author", "Victor Carvalho")
        published = request.form.get("published") == "on"
        post = Post(title=title, slug=make_slug(title), content=content,
                    excerpt=excerpt, cover_url=cover, author=author, published=published)
        db.session.add(post)
        db.session.commit()
        flash("Post criado!", "success")
        return redirect(url_for("admin_posts"))
    return render_template("admin/post_form.html", post=None)

@app.route("/admin/posts/<int:post_id>/editar", methods=["GET", "POST"])
@login_required
def admin_post_edit(post_id):
    post = Post.query.get_or_404(post_id)
    if request.method == "POST":
        post.title     = request.form.get("title", post.title)
        post.content   = request.form.get("content", post.content)
        post.excerpt   = request.form.get("excerpt", post.excerpt)
        post.cover_url = request.form.get("cover_url", post.cover_url)
        post.author    = request.form.get("author", post.author)
        post.published = request.form.get("published") == "on"
        db.session.commit()
        flash("Post atualizado!", "success")
        return redirect(url_for("admin_posts"))
    return render_template("admin/post_form.html", post=post)

@app.route("/admin/posts/<int:post_id>/deletar", methods=["POST"])
@login_required
def admin_post_delete(post_id):
    post = Post.query.get_or_404(post_id)
    db.session.delete(post)
    db.session.commit()
    flash("Post removido.", "info")
    return redirect(url_for("admin_posts"))

@app.route("/admin/assinantes")
@login_required
def admin_subscribers():
    page = request.args.get("page", 1, type=int)
    subs = Subscriber.query.order_by(Subscriber.created_at.desc()).paginate(page=page, per_page=20)
    return render_template("admin/subscribers.html", subs=subs)

@app.route("/admin/assinantes/<int:sub_id>")
@login_required
def admin_subscriber_detail(sub_id):
    sub = Subscriber.query.get_or_404(sub_id)
    return render_template("admin/subscriber_detail.html", sub=sub)

@app.route("/admin/assinantes/<int:sub_id>/deletar", methods=["POST"])
@login_required
def admin_subscriber_delete(sub_id):
    sub = Subscriber.query.get_or_404(sub_id)
    db.session.delete(sub)
    db.session.commit()
    flash("Assinante removido.", "info")
    return redirect(url_for("admin_subscribers"))

@app.route("/admin/assinantes/exportar")
@login_required
def admin_export():
    import csv, io
    subs   = Subscriber.query.all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID","Email","Nome","WhatsApp","Fonte","Escritorio",
                     "Anos Advocacia","Area","Aluno FAPREV","Negocio Digital","Cadastrado"])
    for s in subs:
        writer.writerow([s.id, s.email, s.name, s.whatsapp, s.source,
                         s.has_office, s.years_law, s.area, s.is_student,
                         s.has_digital_biz, s.created_at.strftime("%d/%m/%Y %H:%M")])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=assinantes.csv"})

@app.route("/admin/gerar-imagem", methods=["POST"])
@login_required
def admin_generate_image():
    data    = request.get_json(silent=True) or {}
    title   = (data.get("title") or "").strip()
    content = (data.get("content") or "").strip()
    custom_prompt = (data.get("custom_prompt") or "").strip()

    if not title:
        return jsonify(ok=False, error="Informe o titulo antes de gerar a imagem.")
    if not GEMINI_API_KEY and not OPENROUTER_API_KEY:
        return jsonify(ok=False, error="Nenhuma API Key configurada no .env")
    try:
        # Use the user's custom prompt, or generate automatically
        img_prompt = custom_prompt if custom_prompt else gemini_build_image_prompt(title, content)
        img_bytes  = gemini_generate_image(img_prompt)
        image_url  = save_image(img_bytes)
        return jsonify(ok=True, image_url=image_url, prompt=img_prompt)
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else "?"
        try: detail = e.response.json()
        except Exception: detail = e.response.text if e.response else str(e)
        return jsonify(ok=False, error=f"Erro HTTP {status}: {detail}")
    except Exception as e:
        return jsonify(ok=False, error=str(e))


@app.route("/admin/configuracoes", methods=["GET", "POST"])
@login_required
def admin_settings():
    global OPENROUTER_API_KEY, GEMINI_API_KEY
    env_path = os.path.join(os.path.dirname(__file__), ".env")

    if request.method == "POST":
        new_gemini    = (request.form.get("gemini_key")    or "").strip()
        new_openrouter = (request.form.get("openrouter_key") or "").strip()

        # Update global variables at runtime
        GEMINI_API_KEY      = new_gemini
        OPENROUTER_API_KEY  = new_openrouter
        os.environ["GEMINI_API_KEY"]      = new_gemini
        os.environ["OPENROUTER_API_KEY"]  = new_openrouter

        # Read the current .env and replace/append lines
        lines = []
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

        def _set_key(lines, key, value):
            found = False
            new_lines = []
            for line in lines:
                if line.strip().startswith(f"{key}="):
                    new_lines.append(f"{key}={value}\n")
                    found = True
                else:
                    new_lines.append(line)
            if not found:
                new_lines.append(f"\n{key}={value}\n")
            return new_lines

        lines = _set_key(lines, "GEMINI_API_KEY",     new_gemini)
        lines = _set_key(lines, "OPENROUTER_API_KEY", new_openrouter)

        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(lines)

        flash("Chaves salvas e ativadas com sucesso!", "success")
        return redirect(url_for("admin_settings"))

    return render_template("admin/settings.html",
                           gemini_key=GEMINI_API_KEY,
                           openrouter_key=OPENROUTER_API_KEY)

@app.route("/admin/senha", methods=["GET", "POST"])
@login_required
def admin_change_password():
    if request.method == "POST":
        current = request.form.get("current", "")
        if not check_password_hash(current_user.password, current):
            flash("Senha atual incorreta.", "error")
        else:
            new_pw  = request.form.get("new_password", "")
            confirm = request.form.get("confirm", "")
            if new_pw != confirm:
                flash("As senhas nao coincidem.", "error")
            elif len(new_pw) < 6:
                flash("Minimo 6 caracteres.", "error")
            else:
                current_user.password = generate_password_hash(new_pw)
                db.session.commit()
                flash("Senha alterada!", "success")
    return render_template("admin/change_password.html")

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=8080)
