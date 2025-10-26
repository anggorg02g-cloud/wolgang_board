# app.py
import os
import hashlib
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from math import ceil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXT = {'png','jpg','jpeg','gif','webp'}

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'board.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
# admin password (환경변수로 설정 권장)
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'adminpass')

db = SQLAlchemy(app)

# Models
class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200))
    body = db.Column(db.Text)
    category = db.Column(db.String(50))  # '익명' or '홍보'
    image = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    deleted = db.Column(db.Boolean, default=False)
    ip_hash = db.Column(db.String(64), nullable=True)  # for moderation only

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'))
    body = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    ip_hash = db.Column(db.String(64), nullable=True)

# utility
def hash_ip(ip):
    if not ip: return None
    # 간단 해시(=관리목적으로만); 실제 서비스면 salt+HMAC 사용
    return hashlib.sha256((ip + app.config['SECRET_KEY']).encode()).hexdigest()

def allowed_file(fname):
    return '.' in fname and fname.rsplit('.',1)[1].lower() in ALLOWED_EXT

# Routes
@app.route('/')
def index():
    q = request.args.get('q','').strip()
    cat = request.args.get('cat','all')
    page = max(int(request.args.get('page',1)),1)
    per_page = 8

    qry = Post.query.filter_by(deleted=False)
    if cat in ('익명','홍보'):
        qry = qry.filter_by(category=cat)
    if q:
        like = f"%{q}%"
        qry = qry.filter((Post.title.ilike(like)) | (Post.body.ilike(like)))

    total = qry.count()
    posts = qry.order_by(Post.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    pages = ceil(total/per_page) if total>0 else 1
    return render_template('index.html', posts=posts, page=page, pages=pages, q=q, cat=cat, total=total)

@app.route('/post/new', methods=['GET','POST'])
def new_post():
    if request.method=='POST':
        title = request.form.get('title','').strip()
        body = request.form.get('body','').strip()
        category = request.form.get('category','익명')
        if not title or not body:
            flash('제목과 본문을 입력해 주세요.')
            return redirect(url_for('new_post'))

        image_filename = None
        f = request.files.get('image')
        if f and f.filename:
            if allowed_file(f.filename):
                fname = secure_filename(f.filename)
                # 시간/랜덤 붙이기
                fname = f"{int(datetime.utcnow().timestamp())}_{fname}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], fname)
                f.save(path)
                image_filename = fname
            else:
                flash('허용되지 않는 파일 형식입니다.')
                return redirect(url_for('new_post'))

        ip = request.remote_addr
        p = Post(title=title, body=body, category=category, image=image_filename, ip_hash=hash_ip(ip))
        db.session.add(p)
        db.session.commit()
        flash('글이 등록되었습니다.')
        return redirect(url_for('index'))
    return render_template('new_post.html')

@app.route('/post/<int:post_id>', methods=['GET','POST'])
def view_post(post_id):
    p = Post.query.get_or_404(post_id)
    if p.deleted:
        abort(404)
    if request.method=='POST':
        body = request.form.get('body','').strip()
        if not body:
            flash('댓글 내용을 입력하세요.')
            return redirect(url_for('view_post', post_id=post_id))
        c = Comment(post_id=post_id, body=body, ip_hash=hash_ip(request.remote_addr))
        db.session.add(c)
        db.session.commit()
        flash('댓글이 등록되었습니다.')
        return redirect(url_for('view_post', post_id=post_id))
    comments = Comment.query.filter_by(post_id=post_id).order_by(Comment.created_at.asc()).all()
    return render_template('view_post.html', p=p, comments=comments)

# admin simple panel (폼에 비밀번호)
@app.route('/admin', methods=['GET','POST'])
def admin():
    if request.method=='POST':
        pwd = request.form.get('password','')
        action = request.form.get('action')
        post_id = request.form.get('post_id')
        if pwd != ADMIN_PASSWORD:
            flash('관리자 비밀번호가 틀립니다.')
            return redirect(url_for('admin'))
        if action == 'delete' and post_id:
            p = Post.query.get(int(post_id))
            if p:
                p.deleted = True
                db.session.commit()
                flash('게시글 삭제(soft) 처리되었습니다.')
        return redirect(url_for('admin'))
    posts = Post.query.order_by(Post.created_at.desc()).limit(100).all()
    return render_template('admin.html', posts=posts)

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# 초기화용
@app.cli.command('initdb')
def initdb():
    db.create_all()
    print("DB initialized.")

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0')
