import os, sqlite3, secrets, csv, io, re
from datetime import datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask import Flask, render_template, request, redirect, url_for, session, flash, g

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, 'psikotes.db')
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
USE_POSTGRES = DATABASE_URL.startswith(('postgres://', 'postgresql://'))
UPLOAD_DIR = os.path.join(BASE, 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY') or ('local-development-' + secrets.token_hex(16))
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('COOKIE_SECURE', '0') == '1'
if os.environ.get('RENDER') and not os.environ.get('SECRET_KEY'):
    raise RuntimeError('SECRET_KEY wajib diatur pada environment hosting.')
ALLOWED = {'xlsx', 'docx', 'pdf'}


class HybridRow(tuple):
    def __new__(cls, values, columns):
        obj = super().__new__(cls, values)
        obj.columns = columns
        return obj
    def __getitem__(self, key):
        if isinstance(key, str):
            key = self.columns.index(key)
        return super().__getitem__(key)

class PGCursor:
    def __init__(self, cursor): self.cursor = cursor
    def execute(self, sql, params=()):
        self.cursor.execute(sql.replace('?', '%s'), params)
        return self
    def fetchone(self):
        row = self.cursor.fetchone()
        if row is None: return None
        return HybridRow(row, [d[0] for d in self.cursor.description])
    def fetchall(self):
        cols = [d[0] for d in self.cursor.description]
        return [HybridRow(row, cols) for row in self.cursor.fetchall()]

class PGConnection:
    def __init__(self, url):
        import psycopg2
        self.conn = psycopg2.connect(url, sslmode='require')
    def execute(self, sql, params=()):
        cur = self.conn.cursor()
        return PGCursor(cur).execute(sql, params)
    def executescript(self, sql):
        cur = self.conn.cursor(); cur.execute(sql)
    def commit(self): self.conn.commit()
    def rollback(self): self.conn.rollback()
    def close(self): self.conn.close()

def connect_db():
    if USE_POSTGRES:
        return PGConnection(DATABASE_URL)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn

def db():
    if 'db' not in g:
        g.db = connect_db()
    return g.db

@app.teardown_appcontext
def close_db(_=None):
    conn = g.pop('db', None)
    if conn is not None: conn.close()

def init_db():
    conn = connect_db()
    if USE_POSTGRES:
        schema = '''
        CREATE TABLE IF NOT EXISTS users (
          id BIGSERIAL PRIMARY KEY, username TEXT UNIQUE NOT NULL,
          password TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'student',
          is_premium INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS questions (
          id BIGSERIAL PRIMARY KEY, program TEXT NOT NULL, category TEXT NOT NULL,
          question TEXT NOT NULL, option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT, option_e TEXT,
          answer TEXT, explanation TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS attempts (
          id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL, program TEXT NOT NULL,
          category TEXT NOT NULL, total INTEGER NOT NULL, correct INTEGER NOT NULL,
          score DOUBLE PRECISION NOT NULL, created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id)
        );
        '''
    else:
        schema = '''
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
          password TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'student',
          is_premium INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS questions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, program TEXT NOT NULL, category TEXT NOT NULL,
          question TEXT NOT NULL, option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT, option_e TEXT,
          answer TEXT, explanation TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS attempts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, program TEXT NOT NULL,
          category TEXT NOT NULL, total INTEGER NOT NULL, correct INTEGER NOT NULL,
          score REAL NOT NULL, created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id)
        );
        '''
    conn.executescript(schema)
    admin_user = os.environ.get('ADMIN_USERNAME', 'admin')
    admin = conn.execute('SELECT id FROM users WHERE username=?', (admin_user,)).fetchone()
    if not admin:
        admin_password = os.environ.get('ADMIN_PASSWORD', 'admin12345')
        if os.environ.get('RENDER') and admin_password == 'admin12345':
            raise RuntimeError('Atur ADMIN_PASSWORD yang kuat di environment Render sebelum deploy.')
        conn.execute('INSERT INTO users(username,password,full_name,role,is_premium,created_at) VALUES(?,?,?,?,?,?)',
                     (admin_user, generate_password_hash(admin_password), 'Administrator', 'admin', 1, datetime.now().isoformat(timespec='seconds')))
    count = conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0]
    if count == 0:
        samples = [
          ('CPNS','TIU','Jika 2, 4, 6, 8, ... angka berikutnya adalah?','9','10','11','12','','B','Pola bilangan bertambah 2.'),
          ('CPNS','TWK','Dasar negara Republik Indonesia adalah ...','UUD 1945','Pancasila','Bhinneka Tunggal Ika','Proklamasi','','B','Pancasila merupakan dasar negara Indonesia.'),
          ('POLRI','Numerik','Jika 5 orang menyelesaikan pekerjaan dalam 6 hari, berapa hari diperlukan 10 orang dengan produktivitas sama?','2','3','4','5','','B','Jumlah pekerja dua kali lipat, waktu menjadi setengah.'),
          ('POLRI','Verbal','Sinonim kata “akurat” adalah ...','Tepat','Lambat','Ragu','Samar','','A','Akurat berarti tepat atau cermat.'),
        ]
        for x in samples:
            conn.execute('INSERT INTO questions(program,category,question,option_a,option_b,option_c,option_d,option_e,answer,explanation,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)', x+(datetime.now().isoformat(timespec='seconds'),))
    conn.commit(); conn.close()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Silakan masuk terlebih dahulu.', 'warning'); return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if session.get('role') != 'admin':
            flash('Halaman ini hanya untuk administrator.', 'danger'); return redirect(url_for('dashboard'))
        return fn(*args, **kwargs)
    return wrapper

def current_user():
    if not session.get('user_id'): return None
    return db().execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()

@app.context_processor
def inject_globals():
    return {'current_user': current_user(), 'year': datetime.now().year}

@app.route('/')
def index():
    stats = {'questions': db().execute('SELECT COUNT(*) FROM questions').fetchone()[0],
             'students': db().execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]}
    return render_template('index.html', stats=stats)

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username=request.form.get('username','').strip(); name=request.form.get('full_name','').strip(); password=request.form.get('password','')
        if len(username)<3 or len(password)<8 or not name:
            flash('Nama wajib diisi, username minimal 3 karakter, password minimal 8 karakter.', 'danger')
        else:
            try:
                db().execute('INSERT INTO users(username,password,full_name,role,is_premium,created_at) VALUES(?,?,?,?,?,?)',
                  (username,generate_password_hash(password),name,'student',0,datetime.now().isoformat(timespec='seconds'))); db().commit()
                flash('Akun berhasil dibuat. Silakan masuk.', 'success'); return redirect(url_for('login'))
            except Exception as exc:
                if isinstance(exc, sqlite3.IntegrityError) or exc.__class__.__name__ in ('IntegrityError', 'UniqueViolation'):
                    db().rollback()
                    flash('Username sudah digunakan.', 'danger')
                else:
                    raise
    return render_template('auth.html', mode='register')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        user=db().execute('SELECT * FROM users WHERE username=?',(request.form.get('username','').strip(),)).fetchone()
        if user and check_password_hash(user['password'],request.form.get('password','')):
            session.clear(); session.update(user_id=user['id'],username=user['username'],role=user['role'])
            flash('Selamat datang, '+user['full_name']+'.','success'); return redirect(url_for('admin_dashboard' if user['role']=='admin' else 'dashboard'))
        flash('Username atau password salah.','danger')
    return render_template('auth.html', mode='login')

@app.route('/logout')
def logout(): session.clear(); flash('Anda telah keluar.','info'); return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    user=current_user()
    attempts=db().execute('SELECT * FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 8',(user['id'],)).fetchall()
    stats=db().execute('SELECT COUNT(*) n, COALESCE(AVG(score),0) avg FROM attempts WHERE user_id=?',(user['id'],)).fetchone()
    return render_template('dashboard.html',user=user,attempts=attempts,stats=stats)

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn=db(); stats={'questions':conn.execute('SELECT COUNT(*) FROM questions').fetchone()[0], 'students':conn.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0], 'premium':conn.execute('SELECT COUNT(*) FROM users WHERE is_premium=1 AND role="student"').fetchone()[0], 'attempts':conn.execute('SELECT COUNT(*) FROM attempts').fetchone()[0]}
    recent=conn.execute('SELECT * FROM questions ORDER BY id DESC LIMIT 8').fetchall()
    return render_template('admin.html',stats=stats,recent=recent)

@app.route('/admin/questions')
@admin_required
def questions():
    program=request.args.get('program',''); category=request.args.get('category','')
    sql='SELECT * FROM questions WHERE 1=1'; args=[]
    if program: sql+=' AND program=?'; args.append(program)
    if category: sql+=' AND category=?'; args.append(category)
    rows=db().execute(sql+' ORDER BY id DESC LIMIT 500',args).fetchall()
    cats=db().execute('SELECT DISTINCT category FROM questions ORDER BY category').fetchall()
    return render_template('questions.html',questions=rows,categories=cats,program=program,category=category)

@app.route('/admin/questions/add', methods=['GET','POST'])
@admin_required
def add_question():
    if request.method=='POST':
        f=request.form; question=f.get('question','').strip(); answer=f.get('answer','').strip().upper()
        if not question or answer not in ['A','B','C','D','E']:
            flash('Pertanyaan dan kunci jawaban A-E wajib diisi.','danger')
        else:
            db().execute('INSERT INTO questions(program,category,question,option_a,option_b,option_c,option_d,option_e,answer,explanation,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
              (f.get('program'),f.get('category'),question,f.get('option_a'),f.get('option_b'),f.get('option_c'),f.get('option_d'),f.get('option_e'),answer,f.get('explanation'),datetime.now().isoformat(timespec='seconds'))); db().commit()
            flash('Soal berhasil ditambahkan.','success'); return redirect(url_for('questions'))
    return render_template('question_form.html')

@app.route('/admin/questions/<int:q_id>/delete', methods=['POST'])
@admin_required
def delete_question(q_id):
    db().execute('DELETE FROM questions WHERE id=?',(q_id,)); db().commit(); flash('Soal dihapus.','info'); return redirect(url_for('questions'))


def parse_upload(path, ext, default_program, default_category):
    records=[]
    if ext=='xlsx':
        from openpyxl import load_workbook
        wb=load_workbook(path, data_only=True, read_only=True); ws=wb.active
        rows=ws.iter_rows(values_only=True); headers=[str(x or '').strip().lower() for x in next(rows,())]
        aliases={'pertanyaan':'question','soal':'question','question':'question','kategori':'category','category':'category','program':'program','a':'option_a','opsi a':'option_a','b':'option_b','opsi b':'option_b','c':'option_c','opsi c':'option_c','d':'option_d','opsi d':'option_d','e':'option_e','opsi e':'option_e','kunci':'answer','jawaban':'answer','answer':'answer','pembahasan':'explanation','explanation':'explanation'}
        mapping={aliases[h]:i for i,h in enumerate(headers) if h in aliases}
        if 'question' not in mapping: raise ValueError('Kolom pertanyaan/soal tidak ditemukan pada baris header.')
        for row in rows:
            def val(key, default=''):
                idx=mapping.get(key); return str(row[idx]).strip() if idx is not None and idx<len(row) and row[idx] is not None else default
            if val('question'):
                records.append({'program':val('program',default_program).upper(),'category':val('category',default_category),'question':val('question'),'option_a':val('option_a'),'option_b':val('option_b'),'option_c':val('option_c'),'option_d':val('option_d'),'option_e':val('option_e'),'answer':val('answer').upper(),'explanation':val('explanation')})
    elif ext=='docx':
        from docx import Document
        doc=Document(path); blocks=[]
        for p in doc.paragraphs:
            if p.text.strip(): blocks.append(p.text.strip())
        for table in doc.tables:
            for row in table.rows: blocks.append(' | '.join(c.text.strip() for c in row.cells))
        # Format: SOAL: ...; A. ...; ...; KUNCI: B; PEMBAHASAN: ...
        current={}
        for line in blocks:
            m=re.match(r'^(SOAL|PERTANYAAN)\s*:\s*(.*)',line,re.I)
            if m:
                if current.get('question'): records.append(current)
                current={'program':default_program,'category':default_category,'question':m.group(2),'option_a':'','option_b':'','option_c':'','option_d':'','option_e':'','answer':'','explanation':''}; continue
            m=re.match(r'^([A-E])\s*[.)]\s*(.*)',line,re.I)
            if m and current: current['option_'+m.group(1).lower()]=m.group(2); continue
            m=re.match(r'^(KUNCI|JAWABAN)\s*:\s*([A-E])',line,re.I)
            if m and current: current['answer']=m.group(2).upper(); continue
            m=re.match(r'^(PEMBAHASAN)\s*:\s*(.*)',line,re.I)
            if m and current: current['explanation']=m.group(2); continue
            m=re.match(r'^KATEGORI\s*:\s*(.*)',line,re.I)
            if m and current: current['category']=m.group(1); continue
        if current.get('question'): records.append(current)
    elif ext=='pdf':
        import pdfplumber
        text='\n'.join((p.extract_text() or '') for p in pdfplumber.open(path).pages)
        # PDF uses the same line-oriented format as DOCX.
        lines=[x.strip() for x in text.splitlines() if x.strip()]; current={}
        for line in lines:
            m=re.match(r'^(?:SOAL|PERTANYAAN)\s*[:.]\s*(.*)',line,re.I)
            if m:
                if current.get('question'): records.append(current)
                current={'program':default_program,'category':default_category,'question':m.group(1),'option_a':'','option_b':'','option_c':'','option_d':'','option_e':'','answer':'','explanation':''}; continue
            m=re.match(r'^([A-E])\s*[.)]\s*(.*)',line,re.I)
            if m and current: current['option_'+m.group(1).lower()]=m.group(2); continue
            m=re.match(r'^(?:KUNCI|JAWABAN)\s*[:.]\s*([A-E])',line,re.I)
            if m and current: current['answer']=m.group(1).upper(); continue
            m=re.match(r'^PEMBAHASAN\s*[:.]\s*(.*)',line,re.I)
            if m and current: current['explanation']=m.group(1); continue
            m=re.match(r'^KATEGORI\s*[:.]\s*(.*)',line,re.I)
            if m and current: current['category']=m.group(1); continue
        if current.get('question'): records.append(current)
    return records

@app.route('/admin/import', methods=['GET','POST'])
@admin_required
def import_questions():
    if request.method=='POST':
        file=request.files.get('file'); program=request.form.get('program','CPNS'); category=request.form.get('category','Umum')
        if not file or not file.filename: flash('Pilih file terlebih dahulu.','danger'); return redirect(url_for('import_questions'))
        ext=file.filename.rsplit('.',1)[-1].lower()
        if ext not in ALLOWED: flash('Format yang didukung: XLSX, DOCX, PDF.','danger'); return redirect(url_for('import_questions'))
        filename=secure_filename(file.filename); path=os.path.join(UPLOAD_DIR, secrets.token_hex(5)+'_'+filename); file.save(path)
        try:
            records=parse_upload(path,ext,program,category)
            valid=[r for r in records if r.get('question') and r.get('answer') in ['A','B','C','D','E']]
            invalid=len(records)-len(valid)
            if not valid: raise ValueError('Tidak ada soal valid. Pastikan format file mengikuti template dan kunci jawaban A-E tersedia.')
            conn=db(); inserted=0
            for r in valid:
                exists=conn.execute('SELECT id FROM questions WHERE question=? AND program=?',(r['question'],r['program'])).fetchone()
                if exists: continue
                conn.execute('INSERT INTO questions(program,category,question,option_a,option_b,option_c,option_d,option_e,answer,explanation,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (r['program'],r['category'],r['question'],r.get('option_a'),r.get('option_b'),r.get('option_c'),r.get('option_d'),r.get('option_e'),r['answer'],r.get('explanation'),datetime.now().isoformat(timespec='seconds'))); inserted+=1
            conn.commit(); flash(f'Import selesai: {inserted} soal ditambahkan, {invalid} baris tidak valid, {len(valid)-inserted} duplikat dilewati.','success')
        except Exception as e: flash('Gagal memproses file: '+str(e),'danger')
        finally:
            try: os.remove(path)
            except OSError: pass
        return redirect(url_for('questions'))
    return render_template('import.html')

@app.route('/admin/users')
@admin_required
def users():
    rows=db().execute('SELECT * FROM users ORDER BY id DESC').fetchall(); return render_template('users.html',users=rows)

@app.route('/admin/users/<int:user_id>/premium', methods=['POST'])
@admin_required
def toggle_premium(user_id):
    u=db().execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if u and u['role']=='student':
        db().execute('UPDATE users SET is_premium=? WHERE id=?',(0 if u['is_premium'] else 1,user_id)); db().commit(); flash('Status paket peserta diperbarui.','success')
    return redirect(url_for('users'))

@app.route('/practice')
@login_required
def practice():
    program=request.args.get('program','CPNS'); category=request.args.get('category','')
    sql='SELECT * FROM questions WHERE program=?'; args=[program]
    if category: sql+=' AND category=?'; args.append(category)
    limit=20 if current_user()['is_premium'] else 10
    rows=db().execute(sql+' ORDER BY RANDOM() LIMIT ?',args+[limit]).fetchall()
    cats=db().execute('SELECT DISTINCT category FROM questions WHERE program=? ORDER BY category',(program,)).fetchall()
    return render_template('practice.html',questions=rows,program=program,category=category,categories=cats)

@app.route('/submit',methods=['POST'])
@login_required
def submit_practice():
    qids=request.form.getlist('question_id'); program=request.form.get('program','CPNS'); category=request.form.get('category','Campuran')
    if not qids: flash('Belum ada soal untuk dikerjakan.','warning'); return redirect(url_for('practice',program=program))
    placeholders=','.join('?' for _ in qids); rows=db().execute(f'SELECT * FROM questions WHERE id IN ({placeholders})',qids).fetchall()
    correct=sum(1 for q in rows if request.form.get('answer_'+str(q['id']),'').upper()==q['answer'])
    total=len(rows); score=round(correct/total*100,2) if total else 0
    db().execute('INSERT INTO attempts(user_id,program,category,total,correct,score,created_at) VALUES(?,?,?,?,?,?,?)',(session['user_id'],program,category,total,correct,score,datetime.now().isoformat(timespec='seconds'))); db().commit()
    return render_template('result.html',questions=rows,correct=correct,total=total,score=score,answers=request.form)

@app.route('/plans')
def plans(): return render_template('plans.html')

@app.route('/health')
def health(): return {'status':'ok','app':'PSIKOTES PRO'}

init_db()

if __name__=='__main__':
    app.run(host='0.0.0.0',port=int(os.environ.get('PORT',5000)),debug=os.environ.get('FLASK_DEBUG')=='1')
