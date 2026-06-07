import os
import sqlite3
import base64
import io
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file, session
from dotenv import load_dotenv
import qrcode
import hashlib
import secrets

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'default-secret-key')
DB_PATH = os.getenv('DATABASE_URL', 'checkpoint.db')


def hash_password(password):
    """Simple password hashing using SHA-256 with salt."""
    salt = secrets.token_hex(16)
    hash_val = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${hash_val}"


def check_password(stored, provided):
    """Verify password against stored hash."""
    try:
        salt, hash_val = stored.split('$')
        return hashlib.sha256((salt + provided).encode()).hexdigest() == hash_val
    except:
        return False

# ─── Email Helper ────────────────────────────────────────────────

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from fpdf import FPDF
import requests as http_requests

def send_email(subject, html_body, recipient=None, pdf_data=None, format='html'):
    """Send email notification (only if SMTP is configured)."""
    if not os.getenv('SMTP_ENABLED', '').lower() == 'true':
        return False

    smtp_server = os.getenv('SMTP_SERVER', 'smtp.gmail.com')
    smtp_port = int(os.getenv('SMTP_PORT', 587))
    smtp_user = os.getenv('SMTP_USER', '')
    smtp_pass = os.getenv('SMTP_PASSWORD', '')
    email_from = os.getenv('EMAIL_FROM', smtp_user)
    email_to = recipient or os.getenv('EMAIL_TO', smtp_user)

    try:
        if format == 'pdf' and pdf_data:
            msg = MIMEMultipart()
            msg['Subject'] = subject
            msg['From'] = email_from
            msg['To'] = email_to
            msg.attach(MIMEText('Check-in Report attached as PDF.', 'plain'))

            part = MIMEBase('application', 'pdf')
            part.set_payload(pdf_data)
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', 'attachment', filename='report.pdf')
            msg.attach(part)
        else:
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = email_from
            msg['To'] = email_to
            msg.attach(MIMEText(html_body, 'html'))

        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False


def generate_pdf_report(rows, title='Checkpoint Report'):
    """Generate a PDF report from check-in data."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Date
    pdf.set_font('Helvetica', '', 10)
    pdf.cell(0, 8, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Table header
    pdf.set_font('Helvetica', 'B', 9)
    pdf.set_fill_color(41, 98, 164)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(50, 7, 'Name', border=1, fill=True)
    pdf.cell(50, 7, 'Email', border=1, fill=True)
    pdf.cell(35, 7, 'Checkpoint', border=1, fill=True)
    pdf.cell(45, 7, 'Time', border=1, fill=True)
    pdf.ln()

    # Table data
    pdf.set_text_color(0, 0, 0)
    pdf.set_font('Helvetica', '', 8)
    fill = False
    for r in rows:
        if fill:
            pdf.set_fill_color(240, 240, 240)
        else:
            pdf.set_fill_color(255, 255, 255)

        name = str(r.get('name', '')).encode('latin-1', 'replace').decode('latin-1')
        email = str(r.get('email', '') or '').encode('latin-1', 'replace').decode('latin-1')
        checkpoint = str(r.get('checkpoint', '')).encode('latin-1', 'replace').decode('latin-1')
        time_str = str(r.get('checked_in_at', '')).encode('latin-1', 'replace').decode('latin-1')

        pdf.cell(50, 6, name, border=1, fill=fill)
        pdf.cell(50, 6, email, border=1, fill=fill)
        pdf.cell(35, 6, checkpoint, border=1, fill=fill)
        pdf.cell(45, 6, time_str, border=1, fill=fill)
        pdf.ln()
        fill = not fill

    # Summary
    pdf.ln(5)
    pdf.set_font('Helvetica', 'I', 9)
    pdf.cell(0, 5, f"Total: {len(rows)} check-ins", new_x="LMARGIN", new_y="NEXT")

    return pdf.output()


def generate_pdf_report_with_charts(rows, cp_b64, user_b64, daily_b64):
    """Generate a PDF report with embedded chart images."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, 'Checkpoint Report', new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Date
    pdf.set_font('Helvetica', '', 10)
    pdf.cell(0, 8, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 8, f"Total: {len(rows)} check-ins", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    # Charts
    charts = [('Check-ins by Checkpoint', cp_b64),
              ('Check-ins by User', user_b64),
              ('Daily Activity', daily_b64)]
    for label, img_b64 in charts:
        pdf.set_font('Helvetica', 'B', 11)
        pdf.cell(0, 8, label, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        img_data = io.BytesIO(base64.b64decode(img_b64))
        pdf.image(img_data, x=15, w=180)
        pdf.ln(5)

    # Table header
    pdf.set_font('Helvetica', 'B', 9)
    pdf.set_fill_color(41, 98, 164)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(50, 7, 'Name', border=1, fill=True)
    pdf.cell(50, 7, 'Email', border=1, fill=True)
    pdf.cell(35, 7, 'Checkpoint', border=1, fill=True)
    pdf.cell(45, 7, 'Time', border=1, fill=True)
    pdf.ln()

    # Table data
    pdf.set_text_color(0, 0, 0)
    pdf.set_font('Helvetica', '', 8)
    fill = False
    for r in rows:
        if fill:
            pdf.set_fill_color(240, 240, 240)
        else:
            pdf.set_fill_color(255, 255, 255)

        name = str(r.get('name', '')).encode('latin-1', 'replace').decode('latin-1')
        email = str(r.get('email', '') or '').encode('latin-1', 'replace').decode('latin-1')
        checkpoint = str(r.get('checkpoint', '')).encode('latin-1', 'replace').decode('latin-1')
        time_str = str(r.get('checked_in_at', '')).encode('latin-1', 'replace').decode('latin-1')

        pdf.cell(50, 6, name, border=1, fill=fill)
        pdf.cell(50, 6, email, border=1, fill=fill)
        pdf.cell(35, 6, checkpoint, border=1, fill=fill)
        pdf.cell(45, 6, time_str, border=1, fill=fill)
        pdf.ln()
        fill = not fill

    return pdf.output()


# ─── WordPress Export ───────────────────────────────────────────────

def get_wp_auth():
    """Return (username, application_password) from env, or (None, None) if not configured."""
    if os.getenv('WP_ENABLED', '').lower() != 'true':
        return None, None
    return (os.getenv('WP_USERNAME', ''),
            os.getenv('WP_APPLICATION_PASSWORD', ''))


def wp_post_exists(site_url, username, app_pass, title):
    """Check if a post with the exact title already exists. Returns post_id or None."""
    try:
        url = f"{site_url.rstrip('/')}/wp-json/wp/v2/posts"
        resp = http_requests.get(
            url,
            auth=(username, app_pass),
            params={'search': title, 'per_page': 1, 'context': 'edit'}
        )
        if resp.status_code == 200 and resp.json():
            return resp.json()[0].get('id')
    except Exception as e:
        print(f"[WP ERROR] Check existing: {e}")
    return None


def publish_to_wordpress(checkins_list, site_url=None, username=None, app_pass=None):
    """Push check-ins as a single WordPress post (table format). Returns (success, message)."""
    wp_url = site_url or os.getenv('WP_SITE_URL', '')
    wp_user = username or os.getenv('WP_USERNAME', '')
    wp_pass = app_pass or os.getenv('WP_APPLICATION_PASSWORD', '')
    wp_status = os.getenv('WP_POST_STATUS', 'draft')

    if not wp_url or not wp_user or not wp_pass:
        return False, 'WordPress not configured. Set WP_SITE_URL, WP_USERNAME, WP_APPLICATION_PASSWORD in .env or Settings.'

    if not checkins_list:
        return False, 'No check-ins to export.'

    # Build title
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
    title = f"Checkpoint Report - {timestamp}"

    # Check if exact post already exists
    existing_id = wp_post_exists(wp_url, wp_user, wp_pass, title)
    if existing_id:
        return False, f'Post already exists (ID: {existing_id}).'

    # Build HTML content
    html = f"""<h2>Checkpoint Report</h2>
<p>Generated: {timestamp}</p>
<p><strong>Total Check-ins:</strong> {len(checkins_list)}</p>
<table style="width:100%;border-collapse:collapse;margin-top:16px;">
<thead><tr style="background:#f1f5f9;">
<th style="border:1px solid #ddd;padding:8px;text-align:left;">User</th>
<th style="border:1px solid #ddd;padding:8px;text-align:left;">Email</th>
<th style="border:1px solid #ddd;padding:8px;text-align:left;">Checkpoint</th>
<th style="border:1px solid #ddd;padding:8px;text-align:left;">Time</th>
</tr></thead><tbody>"""

    for r in checkins_list:
        name = r.get('name', '')
        email = r.get('email') or '-'
        checkpoint = r.get('checkpoint', '')
        time_str = r.get('checked_in_at', '')
        html += f"""<tr>
<td style="border:1px solid #ddd;padding:8px;">{name}</td>
<td style="border:1px solid #ddd;padding:8px;">{email}</td>
<td style="border:1px solid #ddd;padding:8px;">{checkpoint}</td>
<td style="border:1px solid #ddd;padding:8px;">{time_str}</td>
</tr>"""
    html += '</tbody></table>'

    # POST to WordPress REST API
    try:
        api_url = f"{wp_url.rstrip('/')}/wp-json/wp/v2/posts"
        payload = {
            'title': title,
            'content': html,
            'status': wp_status,
            'categories': [],
        }
        resp = http_requests.post(api_url, json=payload, auth=(wp_user, wp_pass))

        if resp.status_code == 201:
            post_data = resp.json()
            link = post_data.get('link', '')
            if wp_status == 'draft':
                return True, f'Created draft ({len(checkins_list)} check-ins). {link}'
            else:
                return True, f'Published post ({len(checkins_list)} check-ins). {link}'
        else:
            return False, f'WordPress API error {resp.status_code}: {resp.text[:200]}'
    except Exception as e:
        return False, f'Failed to connect to WordPress: {e}'


# ─── SFTP Export ────────────────────────────────────────────────────

def sftp_export(checkins_list):
    """Export check-ins as CSV + HTML files via SFTP. Returns (success, message)."""
    if os.getenv('SFTP_ENABLED', '').lower() != 'true':
        return False, 'SFTP export not configured. Enable in Settings.'

    sftp_server = os.getenv('SFTP_SERVER', '')
    sftp_port = int(os.getenv('SFTP_PORT', 22))
    sftp_username = os.getenv('SFTP_USERNAME', '')
    sftp_password = os.getenv('SFTP_PASSWORD', '')
    sftp_remote_path = os.getenv('SFTP_REMOTE_PATH', '/public_html/checkpoint_exports')

    if not sftp_server or not sftp_username or not sftp_password:
        return False, 'SFTP server, username, or password not configured.'
    if not checkins_list:
        return False, 'No check-ins to export.'

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

    # Build CSV content
    csv_lines = ['Name,Email,Checkpoint,Checked In At\n']
    for r in checkins_list:
        name = r.get('name', '').replace(',', ' ').replace('"', '')
        email = (r.get('email') or '').replace(',', ' ')
        checkpoint = r.get('checkpoint', '').replace(',', ' ')
        time_str = r.get('checked_in_at', '')
        csv_lines.append(f'{name},{email},{checkpoint},{time_str}\n')
    csv_content = ''.join(csv_lines)

    # Build HTML content
    html = f"""<html><head><meta charset="utf-8">
<style>
body {{ font-family: Arial, sans-serif; max-width: 900px; margin: 20px auto; padding: 0 20px; }}
h2 {{ color: #1e293b; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
th {{ background: #f1f5f9; border: 1px solid #ddd; padding: 8px; text-align: left; }}
td {{ border: 1px solid #ddd; padding: 8px; }}
</style></head><body>
<h2>Checkpoint Report</h2>
<p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
<p><strong>Total Check-ins:</strong> {len(checkins_list)}</p>
<table><thead><tr><th>User</th><th>Email</th><th>Checkpoint</th><th>Time</th></tr></thead><tbody>"""
    for r in checkins_list:
        html += f"<tr><td>{r.get('name', '')}</td>"
        html += f"<td>{r.get('email') or '-'}</td>"
        html += f"<td>{r.get('checkpoint', '')}</td>"
        html += f"<td>{r.get('checked_in_at', '')}</td></tr>"
    html += '</tbody></table></body></html>'

    try:
        import paramiko

        transport = paramiko.Transport((sftp_server, sftp_port))
        transport.connect(username=sftp_username, password=sftp_password)
        sftp = paramiko.SFTPClient.from_transport(transport)

        # Ensure remote directory exists
        try:
            sftp.stat(sftp_remote_path)
        except FileNotFoundError:
            # Create directory recursively
            parts = sftp_remote_path.strip('/').split('/')
            path_so_far = ''
            for part in parts:
                path_so_far += f'/{part}'
                try:
                    sftp.stat(path_so_far)
                except FileNotFoundError:
                    sftp.mkdir(path_so_far)

        # Upload CSV
        csv_filename = f'checkpoint_{timestamp}.csv'
        csv_remote = f'{sftp_remote_path}/{csv_filename}'
        with sftp.open(csv_remote, 'w') as f:
            f.write(csv_content)

        # Upload HTML
        html_filename = f'checkpoint_{timestamp}.html'
        html_remote = f'{sftp_remote_path}/{html_filename}'
        with sftp.open(html_remote, 'w') as f:
            f.write(html)

        sftp.close()
        transport.close()

        return True, (f'Uploaded {csv_filename} + {html_filename} to '
                      f'{sftp_remote_path} ({len(checkins_list)} check-ins)')
    except Exception as e:
        return False, f'SFTP upload failed: {e}'


# ─── Database Helpers ───────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = lambda cursor, row: dict(zip([column[0] for column in cursor.description], row))
    return conn


def generate_charts(stats_cp, stats_user, daily):
    """Generate chart images as base64 PNG strings: (cp_bar, user_bar, daily_line)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    colors = ['#3b82f6','#ef4444','#10b981','#f59e0b','#8b5cf6','#ec4899','#06b6d4','#f97316','#6366f1','#84cc16']

    def to_b64(fig):
        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format='png', dpi=120, bbox_inches='tight')
        plt.close(fig)
        return base64.b64encode(buf.getvalue()).decode()

    # Bar chart: by checkpoint
    fig, ax = plt.subplots(figsize=(7, max(3, len(stats_cp) * 0.4)))
    if stats_cp:
        ax.barh([s['name'] for s in stats_cp], [s['cnt'] for s in stats_cp],
                color=colors[:len(stats_cp)], height=0.6, edgecolor='white')
        ax.set_xlabel('Check-ins')
        ax.set_title('Check-ins by Checkpoint')
    else:
        ax.text(0.5, 0.5, 'No data', ha='center', va='center', transform=ax.transAxes)
    cp_b64 = to_b64(fig)

    # Bar chart: by user
    fig, ax = plt.subplots(figsize=(7, max(3, len(stats_user) * 0.4)))
    if stats_user:
        ax.barh([s['name'] for s in stats_user], [s['cnt'] for s in stats_user],
                color=colors[:len(stats_user)], height=0.6, edgecolor='white')
        ax.set_xlabel('Check-ins')
        ax.set_title('Check-ins by User')
    else:
        ax.text(0.5, 0.5, 'No data', ha='center', va='center', transform=ax.transAxes)
    user_b64 = to_b64(fig)

    # Line chart: daily activity
    fig, ax = plt.subplots(figsize=(9, 3.5))
    if daily:
        d_rev = sorted(daily, key=lambda x: x['day'])
        dates = [datetime.strptime(d['day'], '%Y-%m-%d') for d in d_rev]
        counts = [d['cnt'] for d in d_rev]
        ax.plot(dates, counts, color='#3b82f6', linewidth=2, marker='o', markersize=4)
        ax.fill_between(dates, counts, alpha=0.1, color='#3b82f6')
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d'))
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(dates)//10)))
        fig.autofmt_xdate(rotation=30)
        ax.set_ylabel('Check-ins')
        ax.set_title('Daily Activity')
        ax.set_ylim(bottom=0)
    else:
        ax.text(0.5, 0.5, 'No data', ha='center', va='center', transform=ax.transAxes)
    daily_b64 = to_b64(fig)

    return cp_b64, user_b64, daily_b64


def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            phone TEXT,
            password TEXT,
            role TEXT DEFAULT 'member',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            location TEXT,
            picture TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            checkpoint_id INTEGER NOT NULL,
            photo TEXT,
            checked_in_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (checkpoint_id) REFERENCES checkpoints(id)
        );

        CREATE TABLE IF NOT EXISTS user_checkpoint (
            checkpoint_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (checkpoint_id, user_id),
            FOREIGN KEY (checkpoint_id) REFERENCES checkpoints(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS admin_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
    ''')
    conn.commit()
    conn.close()


# ─── Auth Helpers ───────────────────────────────────────────────────

def get_admin_credentials():
    return (os.getenv('ADMIN_USERNAME', 'admin'),
            os.getenv('ADMIN_PASSWORD', 'admin123'))


# ─── Database Migration ──────────────────────────────────────────────
def migrate_db():
    """Add missing columns to existing tables."""
    conn = get_db()
    try:
        # Add photo column to checkins if missing
        cols = [r[1] for r in conn.execute('PRAGMA table_info(checkins)').fetchall()]
        if 'photo' not in cols:
            conn.execute('ALTER TABLE checkins ADD COLUMN photo TEXT')
            conn.commit()
    except Exception:
        pass
    try:
        # Add picture column to checkpoints if missing
        cols = [r[1] for r in conn.execute('PRAGMA table_info(checkpoints)').fetchall()]
        if 'picture' not in cols:
            conn.execute('ALTER TABLE checkpoints ADD COLUMN picture TEXT')
            conn.commit()
    except Exception:
        pass
    try:
        # Add password column to users if missing
        cols = [r[1] for r in conn.execute('PRAGMA table_info(users)').fetchall()]
        if 'password' not in cols:
            conn.execute('ALTER TABLE users ADD COLUMN password TEXT')
            conn.commit()
    except Exception:
        pass
    try:
        # Add role column to users if missing
        cols = [r[1] for r in conn.execute('PRAGMA table_info(users)').fetchall()]
        if 'role' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'member'")
            conn.commit()
    except Exception:
        pass
    try:
        # Create custom pages table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS custom_pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                is_visible INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.commit()
    except Exception:
        pass
    conn.close()


migrate_db()


def role_required(min_role):
    """Decorator for role-based access control."""
    role_hierarchy = {'view': 1, 'manage': 2, 'admin': 3}
    min_level = role_hierarchy.get(min_role, 0)

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            # Super admin (from .env) has full access
            if session.get('admin_logged_in'):
                return f(*args, **kwargs)

            # Regular user login
            user_id = session.get('user_id')
            if not user_id:
                return redirect(url_for('user_login'))

            conn = get_db()
            user = conn.execute('SELECT role FROM users WHERE id = ?', (user_id,)).fetchone()
            conn.close()

            if not user:
                session.clear()
                return redirect(url_for('user_login'))

            user_level = role_hierarchy.get(user['role'], 0)
            if user_level < min_level:
                flash('You do not have permission to access this page.', 'error')
                return redirect(url_for('user_dashboard'))

            return f(*args, **kwargs)
        return decorated
    return decorator


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('admin_logged_in') and not session.get('user_id'):
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated


# ─── User Login Routes ──────────────────────────────────────────────

@app.route('/login', methods=['GET', 'POST'])
def user_login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()

        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE email = ? AND password IS NOT NULL', (email,)).fetchone()
        conn.close()

        if user and check_password(user['password'], password):
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            session['user_role'] = user['role']
            flash(f'Welcome, {user["name"]}!', 'success')
            return redirect(url_for('user_dashboard'))

        flash('Invalid email or password.', 'error')

    return render_template('user/login.html')


@app.route('/logout')
def user_logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('index'))


@app.route('/user')
@login_required
def user_dashboard():
    conn = get_db()

    # Get all checkpoints with user assignments
    checkpoints = conn.execute('SELECT * FROM checkpoints ORDER BY created_at DESC').fetchall()

    # Get user info if logged in
    if session.get('user_id'):
        user = conn.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
        # Get checkpoints assigned to this user
        user_checkpoints = conn.execute('''
            SELECT c.* FROM checkpoints c
            JOIN user_checkpoint uc ON c.id = uc.checkpoint_id
            WHERE uc.user_id = ?
            ORDER BY c.name
        ''', (session['user_id'],)).fetchall()
    else:
        user = None
        user_checkpoints = []

    conn.close()
    return render_template('user/dashboard.html',
                           user=user, user_checkpoints=user_checkpoints,
                           all_checkpoints=checkpoints,
                           user_id=session.get('user_id'),
                           user_role=session.get('user_role'))


# ─── QR Code Generator ──────────────────────────────────────────────

def generate_qr_code(data):
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    return img


def qr_code_to_base64(img):
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


# ─── Public Routes ──────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


# User scans QR code → lands here
@app.route('/checkin/<checkpoint_id>')
def checkin_page(checkpoint_id):
    conn = get_db()
    cp = conn.execute('SELECT * FROM checkpoints WHERE id = ?', (checkpoint_id,)).fetchone()
    if not cp:
        flash('Checkpoint not found.', 'error')
        conn.close()
        return redirect(url_for('index'))

    assigned = conn.execute('''
        SELECT u.* FROM users u
        JOIN user_checkpoint uc ON u.id = uc.user_id
        WHERE uc.checkpoint_id = ?
        ORDER BY u.name
    ''', (checkpoint_id,)).fetchall()
    conn.close()
    return render_template('checkin.html', checkpoint=cp, assigned_users=assigned)


# Submit check-in
@app.route('/checkin/<checkpoint_id>/submit', methods=['POST'])
def checkin_submit(checkpoint_id):
    user_id = request.form.get('user_id', '').strip()
    want_email = request.form.get('send_email') == 'on'

    conn = get_db()
    cp = conn.execute('SELECT * FROM checkpoints WHERE id = ?', (checkpoint_id,)).fetchone()
    if not cp:
        flash('Checkpoint not found.', 'error')
        conn.close()
        return redirect(url_for('index'))

    # Get assigned users
    assigned = conn.execute('''
        SELECT u.* FROM users u
        JOIN user_checkpoint uc ON u.id = uc.user_id
        WHERE uc.checkpoint_id = ?
    ''', (checkpoint_id,)).fetchall()

    # If users assigned, only they can check in
    if assigned:
        if not user_id:
            flash('Please select your name from the list above.', 'error')
            conn.close()
            return redirect(url_for('checkin_page', checkpoint_id=checkpoint_id))

        uid = int(user_id)
        valid_uids = [u['id'] for u in assigned]
        if uid not in valid_uids:
            flash('You are not assigned to this checkpoint.', 'error')
            conn.close()
            return redirect(url_for('checkin_page', checkpoint_id=checkpoint_id))

        conn.execute('INSERT INTO checkins (user_id, checkpoint_id) VALUES (?, ?)',
                     (uid, checkpoint_id))
        conn.commit()
        u = conn.execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()
        conn.close()

        # Send email if requested
        if want_email and u.get('email'):
            html = f"<h2>✅ Check-in Confirmed</h2>"
            html += f"<p>Hi <strong>{u['name']}</strong>,</p>"
            html += f"<p>You checked in at <strong>{cp['name']}</strong></p>"
            html += f"<p>Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>"
            html += f"<p>{cp.get('location', '')}</p>"
            send_email(
                f"Check-in Confirmation: {cp['name']}",
                html,
                recipient=u['email']
            )

        return render_template('checkin_success.html', name=u['name'], checkpoint=cp)

    # No assigned users → allow manual entry (fallback)
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    if not name:
        flash('Please enter your name.', 'error')
        conn.close()
        return redirect(url_for('checkin_page', checkpoint_id=checkpoint_id))

    row = conn.execute('SELECT id FROM users WHERE email = ? AND email != ?', (email, '')).fetchone()
    if not row:
        row = conn.execute('SELECT id FROM users WHERE phone = ? AND phone != ?', (phone, '')).fetchone()
    if row:
        uid = row['id']
        conn.execute('UPDATE users SET name=?, email=?, phone=? WHERE id=?', (name, email, phone, uid))
    else:
        cur = conn.execute('INSERT INTO users (name, email, phone) VALUES (?, ?, ?)', (name, email, phone))
        uid = cur.lastrowid

    conn.execute('INSERT INTO checkins (user_id, checkpoint_id) VALUES (?, ?)',
                 (uid, checkpoint_id))
    conn.commit()
    conn.close()

    # Send email to admin (always) + to user if requested
    send_email(
        f"Check-in: {name} → {cp['name']}",
        f"<h2>Check-in Notification</h2>"
        f"<p><strong>User:</strong> {name}</p>"
        f"<p><strong>Email:</strong> {email or 'N/A'}</p>"
        f"<p><strong>Phone:</strong> {phone or 'N/A'}</p>"
        f"<p><strong>Checkpoint:</strong> {cp['name']}</p>"
        f"<p><strong>Time:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>"
    )

    if want_email and email:
        send_email(
            f"Check-in Confirmation: {cp['name']}",
            f"<h2>✅ Check-in Confirmed</h2>"
            f"<p>Hi <strong>{name}</strong>,</p>"
            f"<p>You checked in at <strong>{cp['name']}</strong></p>"
            f"<p>Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>"
            f"<p>{cp.get('location', '')}</p>",
            recipient=email
        )

    return render_template('checkin_success.html', name=name, checkpoint=cp)


# ─── QR Download ────────────────────────────────────────────────────

@app.route('/qr/<int:checkpoint_id>.png')
def download_qr(checkpoint_id):
    conn = get_db()
    cp = conn.execute('SELECT * FROM checkpoints WHERE id = ?', (checkpoint_id,)).fetchone()
    conn.close()
    if not cp:
        return 'Not found', 404

    base_url = request.host_url.rstrip('/')
    url = f"{base_url}/checkin/{checkpoint_id}"
    img = generate_qr_code(url)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png',
                     download_name=f'qr_{cp["name"]}.png',
                     as_attachment=True)


# ─── Admin Routes ───────────────────────────────────────────────────

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')
        admin_user, admin_pass = get_admin_credentials()
        if username == admin_user and password == admin_pass:
            session['admin_logged_in'] = True
            return redirect(url_for('admin_dashboard'))
        flash('Invalid credentials.', 'error')
    return render_template('admin/login.html')


@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    return redirect(url_for('admin_login'))


@app.route('/admin')
@login_required
def admin_dashboard():
    conn = get_db()
    users = conn.execute('SELECT * FROM users ORDER BY created_at DESC').fetchall()
    checkpoints = conn.execute('SELECT * FROM checkpoints ORDER BY created_at DESC').fetchall()
    checkins = conn.execute('''
        SELECT checkins.*, users.name, checkpoints.name as cp_name
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        ORDER BY checkins.checked_in_at DESC
        LIMIT 100
    ''').fetchall()

    stats = conn.execute('SELECT COUNT(*) FROM checkins').fetchone()
    total_checkins = stats['COUNT(*)']
    conn.close()

    return render_template('admin/dashboard.html',
                           users=users, checkpoints=checkpoints,
                           checkins=checkins, total_checkins=total_checkins)


# ─── Admin: Users ───────────────────────────────────────────────────

@app.route('/admin/users')
@login_required
def admin_users():
    conn = get_db()
    users = conn.execute('SELECT * FROM users ORDER BY created_at DESC').fetchall()
    conn.close()
    return render_template('admin/users.html', users=users)


@app.route('/admin/users/add', methods=['POST'])
@role_required('manage')
def admin_users_add():
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    role = request.form.get('role', 'member')
    password = request.form.get('password', '').strip()

    if not name:
        flash('Name is required.', 'error')
        return redirect(url_for('admin_users'))

    conn = get_db()
    try:
        pw_hash = hash_password(password) if password else None
        conn.execute('INSERT INTO users (name, email, phone, role, password) VALUES (?, ?, ?, ?, ?)',
                     (name, email, phone, role, pw_hash))
        conn.commit()
        flash(f'User {name} added.', 'success')
    except sqlite3.IntegrityError:
        flash('Email already exists.', 'error')
    conn.close()
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:user_id>/edit', methods=['POST'])
@role_required('manage')
def admin_users_edit(user_id):
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    role = request.form.get('role', 'member')
    password = request.form.get('password', '').strip()

    if not name:
        flash('Name is required.', 'error')
        return redirect(url_for('admin_users'))

    conn = get_db()
    try:
        pw_hash = hash_password(password) if password else None
        if pw_hash:
            conn.execute('UPDATE users SET name=?, email=?, phone=?, role=?, password=? WHERE id=?',
                         (name, email, phone, role, pw_hash, user_id))
        else:
            conn.execute('UPDATE users SET name=?, email=?, phone=?, role=? WHERE id=?',
                         (name, email, phone, role, user_id))
        conn.commit()
        flash(f'User {name} updated.', 'success')
    except sqlite3.IntegrityError:
        flash('Email already exists.', 'error')
    conn.close()
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@role_required('admin')
def admin_users_delete(user_id):
    conn = get_db()
    conn.execute('DELETE FROM user_checkpoint WHERE user_id = ?', (user_id,))
    conn.execute('DELETE FROM checkins WHERE user_id = ?', (user_id,))
    conn.execute('DELETE FROM users WHERE id = ?', (user_id,))
    conn.commit()
    conn.close()
    flash('User deleted.', 'success')
    return redirect(url_for('admin_users'))


# ─── Admin: Checkpoints ─────────────────────────────────────────────

@app.route('/admin/checkpoints')
@login_required
def admin_checkpoints():
    conn = get_db()
    checkpoints = conn.execute('SELECT * FROM checkpoints ORDER BY created_at DESC').fetchall()
    all_users = conn.execute('SELECT * FROM users ORDER BY name').fetchall()
    for cp in checkpoints:
        cp['assigned'] = conn.execute('''
            SELECT u.* FROM users u
            JOIN user_checkpoint uc ON u.id = uc.user_id
            WHERE uc.checkpoint_id = ?
            ORDER BY u.name
        ''', (cp['id'],)).fetchall()
    conn.close()
    return render_template('admin/checkpoints.html', checkpoints=checkpoints, all_users=all_users)


@app.route('/admin/checkpoints/add', methods=['POST'])
@role_required('manage')
def admin_checkpoints_add():
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    location = request.form.get('location', '').strip()
    user_ids = request.form.getlist('user_ids')
    picture = request.files.get('picture')

    if not name:
        flash('Name is required.', 'error')
        return redirect(url_for('admin_checkpoints'))

    conn = get_db()
    try:
        # Save picture if uploaded
        picture_filename = None
        if picture and picture.filename:
            import uuid
            ext = os.path.splitext(picture.filename)[1] or '.jpg'
            picture_filename = f"{uuid.uuid4().hex}{ext}"
            pic_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'checkpoints')
            os.makedirs(pic_dir, exist_ok=True)
            picture.save(os.path.join(pic_dir, picture_filename))

        cur = conn.execute('INSERT INTO checkpoints (name, description, location, picture) VALUES (?, ?, ?, ?)',
                     (name, description, location, picture_filename))
        cp_id = cur.lastrowid

        for uid in user_ids:
            if uid:
                conn.execute('INSERT INTO user_checkpoint (checkpoint_id, user_id) VALUES (?, ?)',
                             (cp_id, int(uid)))

        conn.commit()
        flash(f'Checkpoint "{name}" added.', 'success')
    except sqlite3.IntegrityError:
        flash('Checkpoint name already exists.', 'error')
    conn.close()
    return redirect(url_for('admin_checkpoints'))


@app.route('/admin/checkpoints/<int:cp_id>/edit', methods=['POST'])
@role_required('manage')
def admin_checkpoints_edit(cp_id):
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    location = request.form.get('location', '').strip()
    user_ids = request.form.getlist('user_ids')
    picture = request.files.get('picture')
    delete_picture = request.form.get('delete_picture') == 'true'

    if not name:
        flash('Name is required.', 'error')
        return redirect(url_for('admin_checkpoints'))

    conn = get_db()
    try:
        # Handle picture
        old_cp = conn.execute('SELECT picture FROM checkpoints WHERE id = ?', (cp_id,)).fetchone()
        old_picture = old_cp['picture'] if old_cp else None

        if delete_picture and old_picture:
            old_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'checkpoints', old_picture)
            if os.path.exists(old_path):
                os.remove(old_path)
            conn.execute('UPDATE checkpoints SET name=?, description=?, location=?, picture=NULL WHERE id=?',
                         (name, description, location, cp_id))
        elif picture and picture.filename:
            import uuid
            ext = os.path.splitext(picture.filename)[1] or '.jpg'
            picture_filename = f"{uuid.uuid4().hex}{ext}"
            pic_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'checkpoints')
            os.makedirs(pic_dir, exist_ok=True)
            picture.save(os.path.join(pic_dir, picture_filename))

            # Delete old picture if exists
            if old_picture:
                old_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'checkpoints', old_picture)
                if os.path.exists(old_path):
                    os.remove(old_path)

            conn.execute('UPDATE checkpoints SET name=?, description=?, location=?, picture=? WHERE id=?',
                         (name, description, location, picture_filename, cp_id))
        else:
            conn.execute('UPDATE checkpoints SET name=?, description=?, location=? WHERE id=?',
                         (name, description, location, cp_id))

        # Update user assignments
        conn.execute('DELETE FROM user_checkpoint WHERE checkpoint_id = ?', (cp_id,))
        for uid in user_ids:
            if uid:
                conn.execute('INSERT INTO user_checkpoint (checkpoint_id, user_id) VALUES (?, ?)',
                             (cp_id, int(uid)))

        conn.commit()
        flash(f'Checkpoint updated.', 'success')
    except sqlite3.IntegrityError:
        flash('Checkpoint name already exists.', 'error')
    conn.close()
    return redirect(url_for('admin_checkpoints'))


@app.route('/admin/checkpoints/<int:cp_id>/delete', methods=['POST'])
@role_required('admin')
def admin_checkpoints_delete(cp_id):
    conn = get_db()
    # Get picture before deleting
    cp = conn.execute('SELECT picture FROM checkpoints WHERE id = ?', (cp_id,)).fetchone()
    conn.execute('DELETE FROM user_checkpoint WHERE checkpoint_id = ?', (cp_id,))
    conn.execute('DELETE FROM checkins WHERE checkpoint_id = ?', (cp_id,))
    conn.execute('DELETE FROM checkpoints WHERE id = ?', (cp_id,))
    conn.commit()
    conn.close()

    # Delete picture file if exists
    if cp and cp['picture']:
        pic_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'checkpoints', cp['picture'])
        if os.path.exists(pic_path):
            os.remove(pic_path)

    flash('Checkpoint deleted.', 'success')
    return redirect(url_for('admin_checkpoints'))


@app.route('/admin/checkpoints/<int:cp_id>/reset', methods=['POST'])
@role_required('manage')
def admin_checkpoints_reset(cp_id):
    cp_name = request.form.get('cp_name', '')
    mode = request.form.get('mode', 'checkins')  # 'checkins' or 'all'

    conn = get_db()
    cp = conn.execute('SELECT * FROM checkpoints WHERE id = ?', (cp_id,)).fetchone()
    if not cp:
        flash('Checkpoint not found.', 'error')
        conn.close()
        return redirect(url_for('admin_checkpoints'))

    # Always clear check-ins
    count = conn.execute('SELECT COUNT(*) FROM checkins WHERE checkpoint_id = ?', (cp_id,)).fetchone()['COUNT(*)']
    conn.execute('DELETE FROM checkins WHERE checkpoint_id = ?', (cp_id,))

    # Optionally clear user assignments too
    if mode == 'all':
        conn.execute('DELETE FROM user_checkpoint WHERE checkpoint_id = ?', (cp_id,))

    conn.commit()
    conn.close()

    if mode == 'all':
        flash(f'"{cp["name"]}" fully reset — {count} check-ins cleared, user assignments removed.', 'success')
    else:
        flash(f'"{cp["name"]}" reset — {count} check-ins cleared, user assignments kept.', 'success')
    return redirect(url_for('admin_checkpoints'))


# ─── Admin: API for QR codes ────────────────────────────────────────

@app.route('/api/checkpoints/<int:cp_id>/qr')
@login_required
def api_qr(cp_id):
    conn = get_db()
    cp = conn.execute('SELECT * FROM checkpoints WHERE id = ?', (cp_id,)).fetchone()
    conn.close()
    if not cp:
        return jsonify({'error': 'Not found'}), 404

    base_url = request.host_url.rstrip('/')
    url = f"{base_url}/checkin/{cp['id']}"
    img = generate_qr_code(url)
    b64 = qr_code_to_base64(img)
    return jsonify({
        'checkpoint_name': cp['name'],
        'url': url,
        'qr_base64': b64
    })


# ─── Admin: Export (with filters) ───────────────────────────────────

@app.route('/admin/export/checkins.csv')
@login_required
def export_checkins():
    cp_id = request.args.get('cp_id', '')
    user_id = request.args.get('user_id', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    query = '''
        SELECT users.name, users.email, checkpoints.name as checkpoint,
               checkins.checked_in_at
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        WHERE 1=1
    '''
    params = []

    if cp_id:
        query += ' AND checkpoints.id = ?'
        params.append(cp_id)
    if user_id:
        query += ' AND users.id = ?'
        params.append(user_id)
    if date_from:
        query += " AND checkins.checked_in_at >= ?"
        params.append(date_from + ' 00:00:00')
    if date_to:
        query += " AND checkins.checked_in_at <= ?"
        params.append(date_to + ' 23:59:59')

    query += ' ORDER BY checkins.checked_in_at DESC'

    conn = get_db()
    rows = conn.execute(query, params).fetchall()
    conn.close()

    lines = ['Name,Email,Checkpoint,Checked In At\n']
    for r in rows:
        name = r['name'].replace(',', ' ').replace('"', '')
        email = (r['email'] or '').replace(',', ' ')
        cp = r['checkpoint'].replace(',', ' ')
        lines.append(f'{name},{email},{cp},{r["checked_in_at"]}\n')

    from flask import Response
    return Response(''.join(lines), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=checkins.csv'})


# ─── Admin: Reports ─────────────────────────────────────────────────

@app.route('/admin/reports')
@login_required
def admin_reports():
    cp_id = request.args.get('cp_id', '')
    user_id = request.args.get('user_id', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    conn = get_db()

    # Build filtered query
    query = '''
        SELECT checkins.*, users.name, users.email,
               checkpoints.name as cp_name, checkpoints.id as cp_id
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        WHERE 1=1
    '''
    params = []
    if cp_id:
        query += ' AND checkpoints.id = ?'
        params.append(cp_id)
    if user_id:
        query += ' AND users.id = ?'
        params.append(user_id)
    if date_from:
        query += " AND checkins.checked_in_at >= ?"
        params.append(date_from + ' 00:00:00')
    if date_to:
        query += " AND checkins.checked_in_at <= ?"
        params.append(date_to + ' 23:59:59')

    query += ' ORDER BY checkins.checked_in_at DESC LIMIT 500'
    checkins = conn.execute(query, params).fetchall()

    # Total count (for filter)
    count_query = query.replace('SELECT checkins.*', 'SELECT COUNT(*) as cnt').replace(' ORDER BY checkins.checked_in_at DESC LIMIT 500', '')
    total = conn.execute(count_query, params).fetchone()['cnt']

    # Stats by checkpoint
    stats_cp = conn.execute('''
        SELECT checkpoints.name, COUNT(*) as cnt
        FROM checkins
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        GROUP BY checkpoints.id
        ORDER BY cnt DESC
    ''').fetchall()

    # Stats by user
    stats_user = conn.execute('''
        SELECT users.name, users.email, COUNT(*) as cnt
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        GROUP BY users.id
        ORDER BY cnt DESC
    ''').fetchall()

    # Daily stats (last 30 days)
    daily = conn.execute('''
        SELECT DATE(checked_in_at) as day, COUNT(*) as cnt
        FROM checkins
        WHERE checked_in_at >= DATE('now', '-30 days')
        GROUP BY DATE(checked_in_at)
        ORDER BY day DESC
    ''').fetchall()

    # All checkpoints and users for filters
    all_checkpoints = conn.execute('SELECT * FROM checkpoints ORDER BY name').fetchall()
    all_users = conn.execute('SELECT * FROM users ORDER BY name').fetchall()
    conn.close()

    return render_template('admin/reports.html',
                           checkins=checkins, total=total,
                           stats_cp=stats_cp, stats_user=stats_user,
                           daily=daily,
                           all_checkpoints=all_checkpoints,
                           all_users=all_users,
                           cp_id=cp_id, user_id=user_id,
                           date_from=date_from, date_to=date_to)


# ─── Admin: Email Settings ──────────────────────────────────────────

@app.route('/admin/settings', methods=['GET', 'POST'])
@role_required('admin')
def admin_settings():
    error = None
    success = None

    if request.method == 'POST':
        smtp_enabled = request.form.get('smtp_enabled') == 'on'
        smtp_server = request.form.get('smtp_server', '').strip()
        smtp_port = request.form.get('smtp_port', '587').strip()
        smtp_user = request.form.get('smtp_user', '').strip()
        smtp_password = request.form.get('smtp_password', '').strip()
        email_from = request.form.get('email_from', '').strip()
        email_to = request.form.get('email_to', '').strip()

        if smtp_enabled and (not smtp_server or not smtp_user or not smtp_password):
            error = 'Server, user and password required when SMTP is enabled.'
        else:
            # Save to .env
            env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
            lines = []
            skip_keys = {'SMTP_ENABLED', 'SMTP_SERVER', 'SMTP_PORT', 'SMTP_USER',
                         'SMTP_PASSWORD', 'EMAIL_FROM', 'EMAIL_TO'}

            if os.path.exists(env_path):
                with open(env_path) as f:
                    for line in f:
                        key = line.split('=')[0].strip()
                        if key in skip_keys and smtp_enabled:
                            continue
                        lines.append(line)

            lines.append('\n# ─── Email ─────────────────────────────────────────────────\n')
            lines.append(f'SMTP_ENABLED={"true" if smtp_enabled else "false"}\n')
            lines.append(f'SMTP_SERVER={smtp_server}\n')
            lines.append(f'SMTP_PORT={smtp_port}\n')
            lines.append(f'SMTP_USER={smtp_user}\n')
            lines.append(f'SMTP_PASSWORD={smtp_password}\n')
            lines.append(f'EMAIL_FROM={email_from}\n')
            lines.append(f'EMAIL_TO={email_to}\n')

            with open(env_path, 'w') as f:
                f.writelines(lines)

            success = 'Email settings saved! Run "Restart" to apply.'

    # Read current settings
    current = {
        'smtp_enabled': os.getenv('SMTP_ENABLED', '').lower() == 'true',
        'smtp_server': os.getenv('SMTP_SERVER', 'smtp.gmail.com'),
        'smtp_port': os.getenv('SMTP_PORT', '587'),
        'smtp_user': os.getenv('SMTP_USER', ''),
        'email_from': os.getenv('EMAIL_FROM', ''),
        'email_to': os.getenv('EMAIL_TO', ''),
        'wp_enabled': os.getenv('WP_ENABLED', '').lower() == 'true',
        'wp_site_url': os.getenv('WP_SITE_URL', ''),
        'wp_username': os.getenv('WP_USERNAME', ''),
        'wp_post_status': os.getenv('WP_POST_STATUS', 'draft'),
        'sftp_enabled': os.getenv('SFTP_ENABLED', '').lower() == 'true',
        'sftp_server': os.getenv('SFTP_SERVER', ''),
        'sftp_port': os.getenv('SFTP_PORT', '22'),
        'sftp_username': os.getenv('SFTP_USERNAME', ''),
        'sftp_remote_path': os.getenv('SFTP_REMOTE_PATH', '/public_html/checkpoint_exports'),
    }

    return render_template('admin/settings.html', current=current,
                           current_admin_user=os.getenv('ADMIN_USERNAME', 'admin'),
                           error=error, success=success)


@app.route('/admin/settings/wordpress', methods=['POST'])
@role_required('admin')
def admin_wordpress_settings():
    wp_enabled = request.form.get('wp_enabled') == 'on'
    wp_site_url = request.form.get('wp_site_url', '').strip()
    wp_username = request.form.get('wp_username', '').strip()
    wp_app_pass = request.form.get('wp_application_password', '').strip()
    wp_post_status = request.form.get('wp_post_status', 'draft').strip()

    # Preserve existing app password if not provided
    if not wp_app_pass:
        wp_app_pass = os.getenv('WP_APPLICATION_PASSWORD', '')

    if wp_enabled and (not wp_site_url or not wp_username or not wp_app_pass):
        flash('Site URL, username, and application password required when WordPress is enabled.', 'error')
        return redirect(url_for('admin_settings'))

    # Save to .env
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    lines = []
    skip_keys = {'WP_ENABLED', 'WP_SITE_URL', 'WP_USERNAME', 'WP_APPLICATION_PASSWORD', 'WP_POST_STATUS'}

    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                key = line.split('=')[0].strip()
                if key in skip_keys and wp_enabled:
                    continue
                lines.append(line)

    lines.append('\n# ─── WordPress ───────────────────────────────────────────────\n')
    lines.append(f'WP_ENABLED={"true" if wp_enabled else "false"}\n')
    lines.append(f'WP_SITE_URL={wp_site_url}\n')
    lines.append(f'WP_USERNAME={wp_username}\n')
    lines.append(f'WP_APPLICATION_PASSWORD={wp_app_pass}\n')
    lines.append(f'WP_POST_STATUS={wp_post_status}\n')

    with open(env_path, 'w') as f:
        f.writelines(lines)

    flash('WordPress settings saved! Restart to apply.', 'success')
    return redirect(url_for('admin_settings'))


@app.route('/admin/settings/sftp', methods=['POST'])
@role_required('admin')
def admin_sftp_settings():
    sftp_enabled = request.form.get('sftp_enabled') == 'on'
    sftp_server = request.form.get('sftp_server', '').strip()
    sftp_port = request.form.get('sftp_port', '22').strip()
    sftp_username = request.form.get('sftp_username', '').strip()
    sftp_password = request.form.get('sftp_password', '').strip()
    sftp_remote_path = request.form.get('sftp_remote_path', '').strip()

    # Preserve existing password if not provided
    if not sftp_password:
        sftp_password = os.getenv('SFTP_PASSWORD', '')

    if sftp_enabled and (not sftp_server or not sftp_username or not sftp_password):
        flash('Server, username, and password required when SFTP is enabled.', 'error')
        return redirect(url_for('admin_settings'))

    if not sftp_remote_path:
        sftp_remote_path = '/public_html/checkpoint_exports'

    # Save to .env
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    lines = []
    skip_keys = {'SFTP_ENABLED', 'SFTP_SERVER', 'SFTP_PORT', 'SFTP_USERNAME', 'SFTP_PASSWORD', 'SFTP_REMOTE_PATH'}

    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                key = line.split('=')[0].strip()
                if key in skip_keys and sftp_enabled:
                    continue
                lines.append(line)

    lines.append('\n# ─── SFTP Export ──────────────────────────────────────────────\n')
    lines.append(f'SFTP_ENABLED={"true" if sftp_enabled else "false"}\n')
    lines.append(f'SFTP_SERVER={sftp_server}\n')
    lines.append(f'SFTP_PORT={sftp_port}\n')
    lines.append(f'SFTP_USERNAME={sftp_username}\n')
    lines.append(f'SFTP_PASSWORD={sftp_password}\n')
    lines.append(f'SFTP_REMOTE_PATH={sftp_remote_path}\n')

    with open(env_path, 'w') as f:
        f.writelines(lines)

    flash('SFTP settings saved! Restart to apply.', 'success')
    return redirect(url_for('admin_settings'))


@app.route('/admin/settings/change-password', methods=['POST'])
@role_required('admin')
def admin_change_password():
    current_pw = request.form.get('current_password', '').strip()
    new_pw = request.form.get('new_password', '').strip()
    confirm_pw = request.form.get('confirm_password', '').strip()
    admin_pw = os.getenv('ADMIN_PASSWORD', 'admin123')

    if current_pw != admin_pw:
        flash('Current password is incorrect.', 'error')
        return redirect(url_for('admin_settings'))
    if new_pw != confirm_pw:
        flash('New passwords do not match.', 'error')
        return redirect(url_for('admin_settings'))
    if len(new_pw) < 4:
        flash('Password must be at least 4 characters.', 'error')
        return redirect(url_for('admin_settings'))

    # Update .env
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    lines = []
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                if line.strip().startswith('ADMIN_PASSWORD'):
                    lines.append(f'ADMIN_PASSWORD={new_pw}\n')
                else:
                    lines.append(line)
    else:
        lines.append(f'ADMIN_PASSWORD={new_pw}\n')

    with open(env_path, 'w') as f:
        f.writelines(lines)

    flash('Password changed! Restart to apply.', 'success')
    return redirect(url_for('admin_settings'))


@app.route('/admin/settings/change-username', methods=['POST'])
@role_required('admin')
def admin_change_username():
    new_username = request.form.get('new_username', '').strip()
    if len(new_username) < 3:
        flash('Username must be at least 3 characters.', 'error')
        return redirect(url_for('admin_settings'))

    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    lines = []
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                if line.strip().startswith('ADMIN_USERNAME'):
                    lines.append(f'ADMIN_USERNAME={new_username}\n')
                else:
                    lines.append(line)
    else:
        lines.append(f'ADMIN_USERNAME={new_username}\n')

    with open(env_path, 'w') as f:
        f.writelines(lines)

    flash('Username changed! Restart to apply.', 'success')
    return redirect(url_for('admin_settings'))


@app.route('/admin/settings/restart', methods=['POST'])
@role_required('admin')
def admin_restart():
    import subprocess
    try:
        subprocess.Popen(['kill', '-HUP', str(os.getppid())])
        flash('Server restarting...', 'success')
    except Exception:
        flash('Restart signal sent.', 'success')
    return redirect(url_for('admin_settings'))


@app.route('/admin/settings/test-email', methods=['POST'])
@role_required('admin')
def admin_test_email():
    to = request.form.get('test_to', os.getenv('EMAIL_TO', '')).strip()
    if not to:
        flash('Enter a recipient email address.', 'error')
        return redirect(url_for('admin_settings'))

    ok = send_email(
        'Checkpoint QR — Test Email',
        '<h2>Test Email</h2><p>Email is working! You received this from the Checkpoint QR system.</p>'
        f'<p>Sent at: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>',
        recipient=to
    )
    if ok:
        flash(f'Test email sent to {to}!', 'success')
    else:
        flash('Failed to send test email. Check your SMTP settings.', 'error')
    return redirect(url_for('admin_settings'))


# ─── Admin: Send Report via Email ───────────────────────────────────

@app.route('/admin/reports/email', methods=['POST'])
@login_required
def admin_reports_email():
    email_to = request.form.get('email_to', '').strip()
    email_custom = request.form.get('email_custom', '').strip()
    to = email_custom or email_to or os.getenv('EMAIL_TO', '')
    fmt = request.form.get('format', 'html')  # html or pdf
    cp_id = request.form.get('cp_id', '')
    user_id = request.form.get('user_id', '')
    date_from = request.form.get('date_from', '')
    date_to = request.form.get('date_to', '')

    if not to:
        flash('Select a user or enter a custom email.', 'error')
        return redirect(url_for('admin_reports'))

    conn = get_db()
    base_where = "WHERE 1=1"
    params = []
    if cp_id:
        base_where += " AND checkins.checkpoint_id = ?"
        params.append(cp_id)
    if user_id:
        base_where += " AND checkins.user_id = ?"
        params.append(user_id)
    if date_from:
        base_where += " AND checkins.checked_in_at >= ?"
        params.append(date_from + ' 00:00:00')
    if date_to:
        base_where += " AND checkins.checked_in_at <= ?"
        params.append(date_to + ' 23:59:59')

    # Check-in rows
    rows = conn.execute(f'''
        SELECT users.name, users.email, checkpoints.name as checkpoint,
               checkins.checked_in_at
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        {base_where}
        ORDER BY checkins.checked_in_at DESC
    ''', params).fetchall()

    # Stats for charts
    stats_cp = conn.execute(f'''
        SELECT checkpoints.name, COUNT(*) as cnt
        FROM checkins JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        {base_where}
        GROUP BY checkpoints.name ORDER BY cnt DESC
    ''', params).fetchall()

    stats_user = conn.execute(f'''
        SELECT users.name, COUNT(*) as cnt
        FROM checkins JOIN users ON checkins.user_id = users.id
        {base_where}
        GROUP BY users.name ORDER BY cnt DESC
    ''', params).fetchall()

    daily = conn.execute(f'''
        SELECT DATE(checked_in_at) as day, COUNT(*) as cnt
        FROM checkins {base_where}
        GROUP BY DATE(checked_in_at) ORDER BY day
    ''', params).fetchall()
    conn.close()

    # Generate chart images
    cp_b64, user_b64, daily_b64 = generate_charts(stats_cp, stats_user, daily)

    subject = f'Checkpoint Report — {len(rows)} check-ins'
    if date_from:
        subject += f' ({date_from}'
        if date_to:
            subject += f' to {date_to}'
        subject += ')'

    if fmt == 'pdf':
        pdf_data = generate_pdf_report_with_charts(rows, cp_b64, user_b64, daily_b64)
        ok = send_email(subject, '', recipient=to, pdf_data=pdf_data, format='pdf')
    else:
        html = '''<html><body style="font-family:Arial,sans-serif;max-width:800px;margin:0 auto;">
            <h2 style="color:#1e293b;">Checkpoint Report</h2>
            <p style="color:#64748b;">Generated: ''' + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + '''</p>
            <p><strong>Total:</strong> ''' + str(len(rows)) + ''' check-ins</p>
            <h3 style="color:#3b82f6;">Charts</h3>
            <img src="data:image/png;base64,''' + cp_b64 + '''" style="max-width:100%;border-radius:8px;margin:12px 0;" />
            <img src="data:image/png;base64,''' + user_b64 + '''" style="max-width:100%;border-radius:8px;margin:12px 0;" />
            <img src="data:image/png;base64,''' + daily_b64 + '''" style="max-width:100%;border-radius:8px;margin:12px 0;" />
            <h3 style="color:#3b82f6;">Check-in Log</h3>
            <table border="1" cellpadding="8" style="border-collapse:collapse;width:100%;">
            <tr style="background:#f1f5f9;"><th>Name</th><th>Email</th><th>Checkpoint</th><th>Time</th></tr>'''
        for r in rows:
            html += f'<tr><td>{r["name"]}</td><td>{r["email"] or "-"}</td>'
            html += f'<td>{r["checkpoint"]}</td><td>{r["checked_in_at"]}</td></tr>'
        html += '</table></body></html>'
        ok = send_email(subject, html, recipient=to, format='html')

    if ok:
        flash(f'Report sent to {to}!', 'success')
    else:
        flash('Failed to send report. Check email settings.', 'error')
    return redirect(url_for('admin_reports'))


# ─── Admin: Export to WordPress ────────────────────────────────────

@app.route('/admin/reports/wordpress', methods=['POST'])
@login_required
def admin_reports_wordpress():
    cp_id = request.form.get('cp_id', '')
    user_id = request.form.get('user_id', '')
    date_from = request.form.get('date_from', '')
    date_to = request.form.get('date_to', '')

    conn = get_db()
    base_where = "WHERE 1=1"
    params = []
    if cp_id:
        base_where += " AND checkins.checkpoint_id = ?"
        params.append(cp_id)
    if user_id:
        base_where += " AND checkins.user_id = ?"
        params.append(user_id)
    if date_from:
        base_where += " AND checkins.checked_in_at >= ?"
        params.append(date_from + ' 00:00:00')
    if date_to:
        base_where += " AND checkins.checked_in_at <= ?"
        params.append(date_to + ' 23:59:59')

    rows = conn.execute(f'''
        SELECT users.name, users.email, checkpoints.name as checkpoint,
               checkins.checked_in_at
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        {base_where}
        ORDER BY checkins.checked_in_at DESC
    ''', params).fetchall()
    conn.close()

    if not rows:
        flash('No check-ins to export.', 'error')
        return redirect(url_for('admin_reports'))

    # Convert to list of dicts for publish_to_wordpress
    checkins_list = [dict(r) for r in rows]
    success, message = publish_to_wordpress(checkins_list)

    if success:
        flash(message, 'success')
    else:
        flash(message, 'error')

    return redirect(url_for('admin_reports'))


# ─── Admin: Export via SFTP ────────────────────────────────────────

@app.route('/admin/reports/sftp', methods=['POST'])
@login_required
def admin_reports_sftp():
    cp_id = request.form.get('cp_id', '')
    user_id = request.form.get('user_id', '')
    date_from = request.form.get('date_from', '')
    date_to = request.form.get('date_to', '')

    conn = get_db()
    base_where = "WHERE 1=1"
    params = []
    if cp_id:
        base_where += " AND checkins.checkpoint_id = ?"
        params.append(cp_id)
    if user_id:
        base_where += " AND checkins.user_id = ?"
        params.append(user_id)
    if date_from:
        base_where += " AND checkins.checked_in_at >= ?"
        params.append(date_from + ' 00:00:00')
    if date_to:
        base_where += " AND checkins.checked_in_at <= ?"
        params.append(date_to + ' 23:59:59')

    rows = conn.execute(f'''
        SELECT users.name, users.email, checkpoints.name as checkpoint,
               checkins.checked_in_at
        FROM checkins
        JOIN users ON checkins.user_id = users.id
        JOIN checkpoints ON checkins.checkpoint_id = checkpoints.id
        {base_where}
        ORDER BY checkins.checked_in_at DESC
    ''', params).fetchall()
    conn.close()

    if not rows:
        flash('No check-ins to export.', 'error')
        return redirect(url_for('admin_reports'))

    checkins_list = [dict(r) for r in rows]
    success, message = sftp_export(checkins_list)

    if success:
        flash(message, 'success')
    else:
        flash(message, 'error')

    return redirect(url_for('admin_reports'))


# ─── Custom HTML Pages ──────────────────────────────────────────────

@app.route('/page/<slug>')
def custom_page(slug):
    conn = get_db()
    page = conn.execute('SELECT * FROM custom_pages WHERE slug = ? AND is_visible = 1', (slug,)).fetchone()
    conn.close()
    if not page:
        flash('Page not found.', 'error')
        return redirect(url_for('index'))
    return render_template('custom_page.html', page=page)


@app.route('/admin/pages')
@login_required
def admin_pages():
    conn = get_db()
    pages = conn.execute('SELECT * FROM custom_pages ORDER BY sort_order, created_at DESC').fetchall()
    conn.close()
    return render_template('admin/pages.html', pages=pages)


@app.route('/admin/pages/add', methods=['POST'])
@role_required('manage')
def admin_pages_add():
    title = request.form.get('title', '').strip()
    slug = request.form.get('slug', '').strip().lower().replace('_', '-')
    content = request.form.get('content', '').strip()
    is_visible = 1 if request.form.get('is_visible') else 0

    if not title or not slug or not content:
        flash('All fields are required.', 'error')
        return redirect(url_for('admin_pages'))

    conn = get_db()
    try:
        conn.execute('INSERT INTO custom_pages (title, slug, content, is_visible) VALUES (?, ?, ?, ?)',
                     (title, slug, content, is_visible))
        conn.commit()
        flash(f'Page "{title}" added.', 'success')
    except sqlite3.IntegrityError:
        flash('Slug already exists. Use a unique URL slug.', 'error')
    conn.close()
    return redirect(url_for('admin_pages'))


@app.route('/admin/pages/<int:page_id>/edit', methods=['POST'])
@role_required('manage')
def admin_pages_edit(page_id):
    title = request.form.get('title', '').strip()
    slug = request.form.get('slug', '').strip().lower().replace('_', '-')
    content = request.form.get('content', '').strip()
    is_visible = 1 if request.form.get('is_visible') else 0

    if not title or not slug or not content:
        flash('All fields are required.', 'error')
        return redirect(url_for('admin_pages'))

    conn = get_db()
    try:
        conn.execute('UPDATE custom_pages SET title=?, slug=?, content=?, is_visible=? WHERE id=?',
                     (title, slug, content, is_visible, page_id))
        conn.commit()
        flash('Page updated.', 'success')
    except sqlite3.IntegrityError:
        flash('Slug already exists. Use a unique URL slug.', 'error')
    conn.close()
    return redirect(url_for('admin_pages'))


@app.route('/admin/pages/<int:page_id>/delete', methods=['POST'])
@role_required('manage')
def admin_pages_delete(page_id):
    conn = get_db()
    conn.execute('DELETE FROM custom_pages WHERE id = ?', (page_id,))
    conn.commit()
    conn.close()
    flash('Page deleted.', 'success')
    return redirect(url_for('admin_pages'))


# ─── Start ──────────────────────────────────────────────────────────

# Always initialize DB on startup (gunicorn or direct)
init_db()

if __name__ == '__main__':
    debug_mode = os.getenv('FLASK_ENV') == 'development'
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', 5000)), debug=debug_mode)
