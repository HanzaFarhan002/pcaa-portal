from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import os, random, pandas as pd
from datetime import datetime

app = Flask(__name__)
app.secret_key = "pcaa_secret_key"

# 1. DATABASE CONFIG
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'pcaa_database.db')
db = SQLAlchemy(app)

# 2. MODELS
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False) 
    role = db.Column(db.String(20), nullable=False)

class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    module_num = db.Column(db.Integer, nullable=False)
    topic = db.Column(db.String(100), default="General")
    question_text = db.Column(db.Text, nullable=False)
    option_a, option_b, option_c, option_d = db.Column(db.String(200)), db.Column(db.String(200)), db.Column(db.String(200)), db.Column(db.String(200))
    correct_answer = db.Column(db.String(1), nullable=False)

class Result(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_email = db.Column(db.String(100), nullable=False)
    module_num, score, total = db.Column(db.Integer), db.Column(db.Integer), db.Column(db.Integer)
    percentage = db.Column(db.Float)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class ModuleSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    module_num = db.Column(db.Integer, unique=True, nullable=False)
    question_limit = db.Column(db.Integer, default=20)
    time_limit = db.Column(db.Integer, default=25) 

# 3. AUTH & DASHBOARDS
@app.route('/')
def home(): return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email, password, role = request.form.get('email'), request.form.get('password'), request.form.get('role')
        if role == 'instructor' and request.form.get('instructor_key') != 'PCAA-ADMIN-2025':
            flash("Invalid Key!"); return redirect(url_for('register'))
        db.session.add(User(email=email, role=role, password=generate_password_hash(password, method='pbkdf2:sha256')))
        db.session.commit(); return redirect(url_for('home'))
    return render_template('register.html')

@app.route('/login', methods=['POST'])
def login():
    user = User.query.filter_by(email=request.form.get('email')).first()
    if user and check_password_hash(user.password, request.form.get('password')):
        session.update({'user_id': user.id, 'user_email': user.email, 'role': user.role})
        return redirect(url_for('instructor_dashboard' if user.role == 'instructor' else 'student_dashboard'))
    return redirect(url_for('home'))

@app.route('/student_dashboard')
def student_dashboard():
    if session.get('role') != 'student': return redirect(url_for('home'))
    hist_asc = Result.query.filter_by(user_email=session['user_email']).order_by(Result.timestamp.asc()).all()
    labels = [r.timestamp.strftime('%d %b') for r in hist_asc][-10:]
    values = [r.percentage for r in hist_asc][-10:]
    modules = ["Mathematics", "Physics", "Electrical Fundamentals", "Electronic Fundamentals", "Digital Techniques", "Materials & Hardware", "Maintenance Practices", "Basic Aerodynamics", "Aircraft Aerodynamics", "Helicopters", "Human Factors", "Legislation", "Propulsion", "Electrical Systems", "Electronics", "Documentation", "Organization"]
    history = Result.query.filter_by(user_email=session['user_email']).order_by(Result.timestamp.desc()).all()
    leaderboard = db.session.query(Result.user_email, db.func.avg(Result.percentage)).group_by(Result.user_email).order_by(db.func.avg(Result.percentage).desc()).limit(5).all()
    return render_template('student_dash.html', modules=modules, history=history, leaderboard=leaderboard, labels=labels, values=values)

@app.route('/instructor_dashboard')
def instructor_dashboard():
    total_q = Question.query.count()
    results = Result.query.order_by(Result.timestamp.desc()).all()
    return render_template('instructor_dash.html', total_q=total_q, results=results)

# 4. SETTINGS & UPLOAD
@app.route('/update_settings', methods=['POST'])
def update_settings():
    mod_num = int(request.form.get('module_num'))
    setting = ModuleSetting.query.filter_by(module_num=mod_num).first()
    if not setting: 
        setting = ModuleSetting(module_num=mod_num)
        db.session.add(setting)
    setting.question_limit = int(request.form.get('question_limit'))
    setting.time_limit = int(request.form.get('time_limit'))
    db.session.commit(); flash("Settings Updated!"); return redirect(url_for('instructor_dashboard'))

@app.route('/bulk_upload', methods=['POST'])
def bulk_upload():
    file = request.files.get('file')
    try:
        df = pd.read_csv(file) if file.filename.endswith('.csv') else pd.read_excel(file)
        df = df.dropna(subset=['question_text', 'correct_answer'])
        for _, row in df.iterrows():
            db.session.add(Question(module_num=int(float(row['module_num'])), topic=row.get('topic', 'General'), question_text=row['question_text'], option_a=row['option_a'], option_b=row['option_b'], option_c=row['option_c'], option_d=row.get('option_d', ''), correct_answer=str(row['correct_answer']).upper().strip()))
        db.session.commit(); flash("Bulk Upload Success!")
    except Exception as e: flash(f"Error: {e}")
    return redirect(url_for('instructor_dashboard'))

# 5. QUIZ ENGINE
@app.route('/quiz/<int:module_num>')
def quiz(module_num):
    set_db = ModuleSetting.query.filter_by(module_num=module_num).first()
    limit = set_db.question_limit if set_db else 20
    time_limit = set_db.time_limit if set_db else 25
    all_qs = Question.query.filter_by(module_num=module_num).all()
    if not all_qs: flash("No Questions!"); return redirect(url_for('student_dashboard'))
    selected = random.sample(all_qs, min(len(all_qs), limit))
    return render_template('quiz.html', questions=selected, module_num=module_num, time_limit=time_limit)

@app.route('/save_score', methods=['POST'])
def save_score():
    data = request.get_json()
    db.session.add(Result(user_email=session['user_email'], module_num=data['module_num'], score=data['score'], total=data['total'], percentage=data['percentage']))
    db.session.commit(); return jsonify({"status": "success"})

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('home'))

if __name__ == '__main__':
    with app.app_context(): db.create_all()
    app.run(debug=True)