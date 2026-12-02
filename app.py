
# ============================================================
# DIGITAL SHEQ - FINAL ONE FILE - NO DUPLICATES
# OHS Act 85 of 1993 | Construction Regs 2014 | COIDA
# Includes: SHE File Checklist + Compliance + Alerts + AI Risk
# + COIDA/CIDB Verify + PayFast/Yoco + Admin + Mobile API
# Run: pip install flask flask-sqlalchemy flask-login requests apscheduler
#      python app.py
# ============================================================

import os, hashlib, urllib.parse, uuid, re, requests
from datetime import date, datetime, timedelta
from flask import Flask, request, jsonify, render_template_string, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, LoginManager, login_user, login_required, current_user, logout_user
from werkzeug.security import generate_password_hash, check_password_hash

# ---------------- CONFIG ----------------
app = Flask(__name__)
app.config['SECRET_KEY'] = 'digital-sheq-sa-2026-final'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///sheq.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

PAYFAST_MERCHANT_ID = "10000100"
PAYFAST_MERCHANT_KEY = "46f0cd694581a"
PAYFAST_PASSPHRASE = ""
PAYFAST_SANDBOX = True
YOCO_SECRET_KEY = "sk_test_xxx"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

PLANS = {
    "starter": {"name": "Starter", "price": 0, "max_projects": 1},
    "pro": {"name": "Pro", "price": 299, "max_projects": 10},
    "enterprise": {"name": "Enterprise", "price": 999, "max_projects": 999},
}

# ---------------- MODELS - ONLY ONCE ----------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    company_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(20))
    cidb_grade = db.Column(db.String(20))
    coida_number = db.Column(db.String(50))
    is_admin = db.Column(db.Boolean, default=False)
    plan = db.Column(db.String(20), default='starter')
    subscription_status = db.Column(db.String(20), default='trial')
    subscription_expiry = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    project_type = db.Column(db.String(100), default='Small Building')
    site_address = db.Column(db.String(300))
    client_name = db.Column(db.String(200))
    compliance_score = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='GREEN')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ChecklistItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    section = db.Column(db.String(100))
    name = db.Column(db.String(200))
    regulation = db.Column(db.String(50))
    status = db.Column(db.String(20), default='MISSING')

class Document(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    doc_type = db.Column(db.String(100), nullable=False)
    file_name = db.Column(db.String(200))
    expiry_date = db.Column(db.Date)
    status = db.Column(db.String(20), default='Valid')

class Incident(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    incident_type = db.Column(db.String(50))
    severity = db.Column(db.String(20))
    description = db.Column(db.Text)
    date_reported = db.Column(db.DateTime, default=datetime.utcnow)

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    plan = db.Column(db.String(20))
    provider = db.Column(db.String(20))
    reference = db.Column(db.String(100))
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(uid):
    return User.query.get(int(uid))

# ---------------- SHE FILE CHECKLIST - CR 2014 ----------------
SHE_FILE = {
    "1. Admin": [
        ("Notification of Construction Work - CR 4", "CR 4"),
        ("Company OHS Policy - Sec 7", "Sec 7"),
        ("COIDA Letter of Good Standing", "COIDA"),
        ("Public Liability Insurance", "CR 5(1)(j)"),
        ("CIDB Registration", "CIDB"),
    ],
    "2. Appointments": [
        ("16(1) - CEO Appointment", "Sec 16(1)"),
        ("16(2) - Assistant CEO", "Sec 16(2)"),
        ("CR 8(1) - Construction Manager", "CR 8(1)"),
        ("CR 8(7) - H&S Officer", "CR 8(7)"),
        ("CR 8(5) - Construction Supervisor", "CR 8(5)"),
        ("First Aider - GSR 3", "GSR 3"),
        ("Fire Fighter - ER 17", "ER 17"),
        ("SHE Representative - Sec 17", "Sec 17"),
        ("Incident Investigator - GAR 9", "GAR 9"),
        ("Risk Assessor - CR 9", "CR 9"),
        ("Fall Protection Plan Developer - CR 10", "CR 10"),
    ],
    "3. Plans & Risk": [
        ("Health & Safety Plan - CR 7", "CR 7"),
        ("Baseline Risk Assessment - CR 5", "CR 5"),
        ("Issue-Based Risk Assessment - CR 9", "CR 9"),
        ("Safe Work Method Statements", "CR 10"),
        ("Fall Protection Plan - CR 10", "CR 10"),
        ("Emergency Evacuation Plan", "ER 17"),
    ],
    "4. Training & Medicals": [
        ("H&S Induction Records", "CR 7(5)"),
        ("Medical Fitness Certificates - CR 7(1)(g)", "CR 7"),
        ("First Aid Level 1", "GSR 3"),
        ("Fire Fighting Training", "ER 17"),
        ("Working at Heights Training", "CR 10"),
    ],
    "5. Inspections": [
        ("Daily Site Inspection - CR 27", "CR 27"),
        ("Scaffold Inspection Register - CR 12", "CR 12"),
        ("Ladder Inspection Register", "GSR 13A"),
        ("Electrical Inspection", "EIR"),
        ("Incident Register - GAR 9", "GAR 9"),
        ("PPE Issue Register", "GSR 2"),
        ("Toolbox Talk Records", "CR 7"),
    ],
}

def generate_checklist(project_id):
    for section, items in SHE_FILE.items():
        for name, reg in items:
            db.session.add(ChecklistItem(project_id=project_id, section=section, name=name, regulation=reg, status='MISSING'))
    db.session.commit()

def calc_score(project_id):
    items = ChecklistItem.query.filter_by(project_id=project_id).all()
    if not items: return 0
    done = len([x for x in items if x.status == 'COMPLETE'])
    return int((done / len(items)) * 100)

def calc_user_score(user_id):
    docs = Document.query.filter_by(user_id=user_id).all()
    expired = len([d for d in docs if d.expiry_date and d.expiry_date < date.today()])
    projects = Project.query.filter_by(user_id=user_id).all()
    if not projects and not docs:
        return 100, "GREEN", []
    alerts = []
    for d in docs:
        if d.expiry_date:
            days = (d.expiry_date - date.today()).days
            if days < 0: alerts.append(f"EXPIRED: {d.doc_type} expired {abs(days)} days ago - STOP WORK RISK")
            elif days <= 7: alerts.append(f"URGENT: {d.doc_type} expires in {days} days")
            elif days <= 30: alerts.append(f"{d.doc_type} expires in {days} days")
    avg = sum([p.compliance_score for p in projects]) / len(projects) if projects else 100
    score = int(avg)
    if expired > 0 or score < 50: status = "RED"
    elif score < 80: status = "AMBER"
    else: status = "GREEN"
    return score, status, alerts

# ---------------- ALERTS - EMAIL + WHATSAPP ----------------
def send_email(to_email, subject, body):
    import smtplib
    from email.mime.text import MIMEText
    try:
        msg = MIMEText(body); msg['Subject']=subject; msg['From']="sheq@app.co.za"; msg['To']=to_email
        with smtplib.SMTP("smtp.gmail.com", 587) as s:
            s.starttls(); s.login("your-sheq-app@gmail.com", "your-app-password"); s.send_message(msg)
        return True
    except Exception as e:
        print(f"Email failed: {e}"); return False

def send_whatsapp(to_number, message):
    try:
        url = f"https://graph.facebook.com/v18.0/YOUR_PHONE_ID/messages"
        headers = {"Authorization": "Bearer YOUR_TOKEN", "Content-Type": "application/json"}
        payload = {"messaging_product": "whatsapp", "to": to_number, "type": "text", "text": {"body": message}}
        r = requests.post(url, headers=headers, json=payload, timeout=5)
        return r.status_code == 200
    except Exception as e:
        print(f"WhatsApp failed: {e}"); return False

def run_daily_alerts():
    for user in User.query.all():
        score, status, alerts = calc_user_score(user.id)
        if alerts:
            msg = f"Hi {user.company_name}\n\nSHEQ ALERT:\n" + "\n".join(alerts)
            send_email(user.email, "SHEQ ALERT", msg)
            if user.phone: send_whatsapp(user.phone, msg)

# ---------------- AI RISK ASSESSMENT ----------------
def generate_risk_assessment(task, location):
    if OPENAI_API_KEY:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=OPENAI_API_KEY)
            resp = client.chat.completions.create(model="gpt-4o-mini", messages=[{"role": "user", "content": f"You are a SACPCMP Construction H&S Officer in SA. Generate a full CR 9 Risk Assessment + Method Statement for: Task: {task}, Location: {location}. Legislation: OHS Act 85 of 1993, Construction Regs 2014 CR 9, CR 10. Format: 1. Project Details 2. Hazard Table | Hazard | Risk | Controls | Responsible (CR 8) 3. PPE (GSR 2) 4. Method Statement steps 5. Emergency Procedure 6. Sign-off"} ], temperature=0.3)
            return resp.choices[0].message.content
        except Exception as e:
            print(f"AI failed: {e}")
    return f"""
RISK ASSESSMENT - {task}
Location: {location} | Regulation: CR 9 - Construction Regs 2014

HAZARDS & CONTROLS:
1. Fall from height - Controls: Harness, edge protection, Fall Protection Plan CR 10, competent supervisor CR 8(5)
2. Falling objects - Controls: Toe boards, exclusion zone, hard hat
3. Manual handling - Controls: Team lift, mechanical aid, training
4. Electrical - Controls: Isolate, lockout, competent electrician
5. Slips/Trips - Controls: Housekeeping, barricade, hi-vis
6. Weather - Controls: Stop work in high wind/rain

PPE: Hard hat, safety boots, hi-vis, gloves, harness, eye protection
METHOD: 1. Induction 2. Inspect equipment 3. Barricade area 4. Do task per steps 5. Inspect 6. Close out
EMERGENCY: First aider on site, emergency number 10177, evacuation point, report Sec 24 if incident.
SIGN-OFF: Risk Assessor ______ Construction Manager CR 8(1) ______ H&S Officer CR 8(7) ______
[Add OPENAI_API_KEY for full AI version]
"""

# ---------------- VERIFICATION - COIDA / CIDB ----------------
def verify_coida(number):
    if not number: return {"valid": False, "status": "MISSING", "msg": "No COIDA number"}
    clean = re.sub(r'[^0-9/]', '', number)
    if not re.match(r'^\d{2}/\d{5,6}/\d{2}$', clean):
        return {"valid": False, "status": "INVALID FORMAT", "msg": f"Should be like 99/123456/01 - got {number}"}
    return {"valid": True, "status": "FORMAT OK", "msg": "Format valid. Verify on Compensation Fund e-COID portal + upload LOGS."}

def verify_cidb(number, grade):
    if not number: return {"valid": False, "status": "MISSING", "msg": "No CIDB number"}
    clean = re.sub(r'[^0-9]', '', str(number))
    if len(clean) < 5: return {"valid": False, "status": "INVALID", "msg": "CIDB too short"}
    return {"valid": True, "status": "FORMAT OK", "msg": f"CIDB {clean} format OK. Grade {grade} - verify on cidb.org.za Register."}

# ---------------- PAYMENTS - PAYFAST + YOCO ----------------
def create_payfast(user, plan_key):
    plan = PLANS[plan_key]
    ref = f"SHEQ-{user.id}-{uuid.uuid4().hex[:8]}"
    data = {"merchant_id": PAYFAST_MERCHANT_ID, "merchant_key": PAYFAST_MERCHANT_KEY,
            "return_url": "https://your-app.co.za/payment/success", "cancel_url": "https://your-app.co.za/payment/cancel",
            "notify_url": "https://your-app.co.za/payment/payfast-notify", "name_first": user.company_name,
            "email_address": user.email, "m_payment_id": ref, "amount": f"{plan['price']:.2f}",
            "item_name": f"Digital SHEQ {plan['name']}", "subscription_type": "1",
            "billing_date": date.today().isoformat(), "recurring_amount": f"{plan['price']:.2f}", "frequency": "3", "cycles": "0"}
    pf = ""
    for k in sorted(data.keys()):
        if data[k] != "": pf += f"{k}={urllib.parse.quote_plus(str(data[k]))}&"
    pf = pf[:-1]
    if PAYFAST_PASSPHRASE: pf += f"&passphrase={urllib.parse.quote_plus(PAYFAST_PASSPHRASE)}"
    data["signature"] = hashlib.md5(pf.encode()).hexdigest()
    url = "https://sandbox.payfast.co.za/eng/process" if PAYFAST_SANDBOX else "https://www.payfast.co.za/eng/process"
    return {"url": url, "data": data, "reference": ref}

# ---------------- TEMPLATES - INLINE, NO FOLDER NEEDED ----------------
BASE_CSS = "<style>body{font-family:Arial;background:#f1f5f9;padding:20px} .card{background:white;padding:20px;border-radius:12px;max-width:600px;margin:20px auto} input,select,textarea{width:100%;padding:12px;margin:8px 0;border:1px solid #ddd;border-radius:8px} button{background:#0f172a;color:white;padding:12px;border:none;border-radius:8px;cursor:pointer;width:100%} table{width:100%;background:white;border-collapse:collapse} td,th{padding:10px;border:1px solid #ddd;text-align:left} .red{background:#dc2626;color:white;padding:15px;border-radius:10px} .green{background:#16a34a;color:white;padding:15px;border-radius:10px} .amber{background:#f59e0b;color:white;padding:15px;border-radius:10px}</style>"

# ---------------- WEB ROUTES ----------------
@app.route('/')
def home():
    return render_template_string(BASE_CSS + "<div class='card'><h1>Digital SHEQ 🇿🇦</h1><p>OHS Act 85 of 1993 | Construction Regs 2014</p><a href='/register'><button>Register</button></a><br><br><a href='/login'><button>Login</button></a><br><br><a href='/pricing'><button>Pricing R299/mo</button></a></div>")

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        if User.query.filter_by(email=request.form['email']).first():
            return "Email already exists - <a href='/login'>Login</a>"
        u = User(email=request.form['email'], company_name=request.form['company_name'], phone=request.form.get('phone',''), cidb_grade=request.form.get('cidb_grade',''), coida_number=request.form.get('coida_number',''), password_hash=generate_password_hash(request.form['password']))
        db.session.add(u); db.session.commit()
        login_user(u); return redirect(url_for('dashboard'))
    return render_template_string(BASE_CSS + "<div class='card'><h2>Register Contractor</h2><form method='POST'><input name='company_name' placeholder='Company Name' required><input name='email' type='email' placeholder='Email' required><input name='phone' placeholder='WhatsApp e.g. 27821234567'><input name='cidb_grade' placeholder='CIDB Grade e.g. 3GB'><input name='coida_number' placeholder='COIDA e.g. 99/123456/01'><input name='password' type='password' placeholder='Password' required><button>Create Account</button></form></div>")

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        u = User.query.filter_by(email=request.form['email']).first()
        if u and check_password_hash(u.password_hash, request.form['password']):
            login_user(u); return redirect(url_for('dashboard'))
        return "Invalid login - <a href='/login'>Try again</a>"
    return render_template_string(BASE_CSS + "<div class='card'><h2>Login</h2><form method='POST'><input name='email' type='email' placeholder='Email' required><input name='password' type='password' placeholder='Password' required><button>Login</button></form></div>")

@app.route('/logout')
@login_required
def logout():
    logout_user(); return redirect(url_for('home'))

@app.route('/dashboard')
@login_required
def dashboard():
    score, status, alerts = calc_user_score(current_user.id)
    projects = Project.query.filter_by(user_id=current_user.id).all()
    docs = Document.query.filter_by(user_id=current_user.id).all()
    coida = verify_coida(current_user.coida_number)
    cidb = verify_cidb(current_user.coida_number, current_user.cidb_grade)
    color = 'green' if status=='GREEN' else 'amber' if status=='AMBER' else 'red'
    alerts_html = "".join([f"<div>{a}</div>" for a in alerts]) or "No alerts - You are compliant ✅"
    proj_html = "".join([f"<div><b>{p.name}</b> - {p.compliance_score}% - <a href='/project/{p.id}'>Open</a> | <a href='/ai-risk/{p.id}'>AI Risk</a></div><br>" for p in projects])
    docs_html = "".join([f"<div>{d.doc_type} - Exp: {d.expiry_date} - {d.status}</div>" for d in docs])
    return render_template_string(BASE_CSS + f"""
    <h2>{current_user.company_name} - Dashboard</h2>
    <div class='{color}'><h1>{score}% - {status}</h1><p>COIDA: {coida['status']} | CIDB: {cidb['status']} | Plan: {current_user.plan} - {current_user.subscription_status}</p></div>
    <div class='card'><h3>Alerts</h3>{alerts_html}</div>
    <div class='card'><h3>Create Project</h3><form method='POST' action='/create-project'><input name='name' placeholder='Project Name e.g. Vanderbijlpark School' required><select name='project_type'><option>Small Building</option><option>Civil</option><option>Electrical</option><option>Roadworks</option><option>Roofing</option></select><input name='site_address' placeholder='Site Address'><button>Generate SHE File Checklist</button></form></div>
    <div class='card'><h3>My Projects</h3>{proj_html or 'No projects yet'}</div>
    <div class='card'><h3>Add Document</h3><form method='POST' action='/add-document'><select name='doc_type'><option>COIDA Letter of Good Standing</option><option>OHS Plan</option><option>Risk Assessment</option><option>Public Liability</option><option>Medical Certificate</option></select><input name='expiry_date' type='date'><button>Add Document</button></form><br>{docs_html}</div>
    <div class='card'><h3>Report Incident</h3><form method='POST' action='/report-incident'><input name='title' placeholder='Incident Title' required><select name='incident_type'><option>Near Miss</option><option>Injury</option><option>Property Damage</option><option>Fatality</option></select><select name='severity'><option>Low</option><option>Medium</option><option>High</option><option>Fatality</option></select><textarea name='description' placeholder='What happened?'></textarea><button>Submit Incident - Sec 24</button></form></div>
    <p><a href='/pricing'>Upgrade to Pro R299</a> | <a href='/verify'>Verify COIDA/CIDB</a> | <a href='/logout'>Logout</a></p>
    """)

@app.route('/create-project', methods=['POST'])
@login_required
def create_project():
    p = Project(user_id=current_user.id, name=request.form['name'], project_type=request.form['project_type'], site_address=request.form.get('site_address',''))
    db.session.add(p); db.session.commit()
    generate_checklist(p.id)
    return redirect(url_for('project_view', project_id=p.id))

@app.route('/project/<int:project_id>')
@login_required
def project_view(project_id):
    p = Project.query.get_or_404(project_id)
    items = ChecklistItem.query.filter_by(project_id=project_id).all()
    score = calc_score(project_id)
    p.compliance_score = score; db.session.commit()
    rows = "".join([f"<tr><td>{i.section}</td><td>{i.name}</td><td>{i.regulation}</td><td>{i.status}</td><td><a href='/checklist/complete/{i.id}'>Mark Complete</a></td></tr>" for i in items])
    return render_template_string(BASE_CSS + f"<h2>{p.name} - SHE File - {score}%</h2><table><tr><th>Section</th><th>Document</th><th>Reg</th><th>Status</th><th>Action</th></tr>{rows}</table><br><a href='/dashboard'>Back</a> | <a href='/ai-risk/{p.id}'>AI Risk Assessment</a>")

@app.route('/checklist/complete/<int:item_id>')
@login_required
def complete_item(item_id):
    item = ChecklistItem.query.get_or_404(item_id)
    item.status = 'COMPLETE'; db.session.commit()
    return redirect(url_for('project_view', project_id=item.project_id))

@app.route('/add-document', methods=['POST'])
@login_required
def add_document():
    exp = request.form.get('expiry_date')
    exp_date = datetime.strptime(exp, "%Y-%m-%d").date() if exp else None
    status = 'Valid'
    if exp_date and exp_date < date.today(): status = 'EXPIRED'
    d = Document(user_id=current_user.id, doc_type=request.form['doc_type'], expiry_date=exp_date, status=status)
    db.session.add(d); db.session.commit()
    return redirect(url_for('dashboard'))

@app.route('/report-incident', methods=['POST'])
@login_required
def report_incident():
    sev = request.form['severity']
    inc = Incident(user_id=current_user.id, title=request.form['title'], incident_type=request.form['incident_type'], severity=sev, description=request.form.get('description',''))
    db.session.add(inc); db.session.commit()
    if sev in ['High','Fatality']:
        send_email(current_user.email, "URGENT: High Severity Incident", f"Incident: {inc.title} - Report to Dept of Labour within 7 days per Sec 24")
    flash("Incident reported")
    return redirect(url_for('dashboard'))

@app.route('/ai-risk/<int:project_id>', methods=['GET','POST'])
@login_required
def ai_risk(project_id):
    p = Project.query.get_or_404(project_id)
    risk = ""
    if request.method == 'POST':
        risk = generate_risk_assessment(request.form['task'], request.form.get('location', p.site_address or 'Site'))
        db.session.add(Document(user_id=current_user.id, doc_type=f"AI Risk Assessment - {request.form['task'][:50]}"))
        db.session.commit()
    return render_template_string(BASE_CSS + f"<div class='card'><h2>AI Risk Assessment - {p.name}</h2><form method='POST'><textarea name='task' placeholder='e.g. Working at heights installing roof trusses, 2 storey, 6 workers' required></textarea><input name='location' placeholder='Location e.g. Vanderbijlpark'><button>Generate Risk Assessment</button></form><pre>{risk}</pre><button onclick='window.print()'>Print / PDF</button></div><a href='/dashboard'>Back</a>")

@app.route('/verify')
@login_required
def verify():
    coida = verify_coida(current_user.coida_number)
    cidb = verify_cidb(current_user.coida_number, current_user.cidb_grade)
    return render_template_string(BASE_CSS + f"<div class='card'><h2>Verification</h2><p><b>COIDA:</b> {coida['status']} - {coida['msg']}</p><p><b>CIDB:</b> {cidb['status']} - {cidb['msg']}</p><p>Check: cidb.org.za | labour.gov.za e-COID</p></div><a href='/dashboard'>Back</a>")

@app.route('/pricing')
@login_required
def pricing():
    cards = ""
    for key, plan in PLANS.items():
        cards += f"<div class='card'><h3>{plan['name']}</h3><h1>R{plan['price']}/month</h1><p>{plan['max_projects']} Projects</p><a href='/subscribe/{key}'><button>Pay with PayFast</button></a></div>"
    return render_template_string(BASE_CSS + f"<h2>Pricing</h2>{cards}<p>Starter Free - 1 Project. Pro R299 - Most Popular.</p><a href='/dashboard'>Back</a>")

@app.route('/subscribe/<plan_key>')
@login_required
def subscribe(plan_key):
    if plan_key not in PLANS: return redirect(url_for('pricing'))
    pf = create_payfast(current_user, plan_key)
    inputs = "".join([f"<input type='hidden' name='{k}' value='{v}'>" for k,v in pf['data'].items()])
    return render_template_string(BASE_CSS + f"<div class='card'><h2>Pay R{PLANS[plan_key]['price']} - {PLANS[plan_key]['name']}</h2><form action='{pf['url']}' method='post'>{inputs}<button>Pay Securely via PayFast</button></form><p>Subscription auto-renews monthly. Cancel anytime.</p></div>")

@app.route('/payment/payfast-notify', methods=['POST'])
def payfast_notify():
    data = request.form.to_dict()
    try:
        uid = int(data['m_payment_id'].split('-')[1])
        u = User.query.get(uid)
        if data.get('payment_status') == 'COMPLETE':
            u.subscription_status = 'active'; u.subscription_expiry = date.today() + timedelta(days=30)
            amt = float(data.get('amount_gross', 0))
            u.plan = 'pro' if amt == 299 else 'enterprise' if amt == 999 else 'starter'
            db.session.add(Payment(user_id=uid, amount=amt, plan=u.plan, provider='payfast', reference=data['m_payment_id'], status='COMPLETE'))
            db.session.commit()
    except Exception as e: print(f"PayFast error: {e}")
    return "OK", 200

@app.route('/payment/success')
@login_required
def payment_success():
    return "Payment successful! <a href='/dashboard'>Go to Dashboard</a>"

# ---------------- ADMIN - FOR YOU ----------------
@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin: return "Access denied - Admin only", 403
    total = User.query.filter_by(is_admin=False).count()
    active = User.query.filter_by(subscription_status='active').count()
    revenue = db.session.query(db.func.sum(Payment.amount)).filter_by(status='COMPLETE').scalar() or 0
    contractors = []
    for u in User.query.filter_by(is_admin=False).all():
        score, status, alerts = calc_user_score(u.id)
        projects = Project.query.filter_by(user_id=u.id).all()
        contractors.append((u, len(projects), score, status))
    contractors.sort(key=lambda x: x[2])
    rows = "".join([f"<tr><td>{u.company_name}</td><td>{u.email}</td><td>{u.plan}</td><td>{u.subscription_status}</td><td>{pc}</td><td>{s}%</td><td>{st}</td></tr>" for u, pc, s, st in contractors])
    incidents = Incident.query.order_by(Incident.date_reported.desc()).limit(10).all()
    inc_html = "".join([f"<p>{i.date_reported} - {i.title} - {i.severity}</p>" for i in incidents])
    return render_template_string(BASE_CSS + f"<h1>Admin Control Room 🔐</h1><p>Contractors: {total} | Active Subs: {active} | Revenue: R{revenue}</p><table><tr><th>Company</th><th>Email</th><th>Plan</th><th>Sub</th><th>Projects</th><th>Score</th><th>Status</th></tr>{rows}</table><h3>Recent Incidents - Sec 24</h3>{inc_html}")

# ---------------- MOBILE API - FOR FLUTTER ----------------
@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    u = User.query.filter_by(email=data['email']).first()
    if u and check_password_hash(u.password_hash, data['password']):
        return jsonify({"success": True, "user_id": u.id, "company": u.company_name})
    return jsonify({"success": False, "message": "Invalid login"}), 401

@app.route('/api/dashboard/<int:user_id>')
def api_dashboard(user_id):
    score, status, alerts = calc_user_score(user_id)
    projects = Project.query.filter_by(user_id=user_id).all()
    return jsonify({"score": score, "status": status, "alerts": alerts, "projects": [{"id": p.id, "name": p.name, "score": p.compliance_score} for p in projects]})

@app.route('/api/checklist/<int:project_id>')
def api_checklist(project_id):
    items = ChecklistItem.query.filter_by(project_id=project_id).all()
    return jsonify([{"id": i.id, "section": i.section, "name": i.name, "regulation": i.regulation, "status": i.status} for i in items])

@app.route('/api/incident', methods=['POST'])
def api_incident():
    data = request.get_json()
    inc = Incident(user_id=data['user_id'], title=data['title'], incident_type=data.get('type','Near Miss'), severity=data.get('severity','Low'), description=data.get('description',''))
    db.session.add(inc); db.session.commit()
    return jsonify({"success": True})

@app.route('/api/ai-risk', methods=['POST'])
def api_ai_risk():
    data = request.get_json()
    risk = generate_risk_assessment(data.get('task',''), data.get('location','Site'))
    return jsonify({"risk": risk})

@app.route('/api/verify-coida', methods=['POST'])
def api_verify_coida():
    data = request.get_json()
    return jsonify(verify_coida(data.get('coida_number')))

# ---------------- RUN ----------------
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        # Create admin once
        if not User.query.filter_by(email='admin@yoursheq.co.za').first():
            admin = User(email='admin@yoursheq.co.za', company_name='Digital SHEQ Admin', password_hash=generate_password_hash('admin123'), is_admin=True, plan='enterprise', subscription_status='active')
            db.session.add(admin); db.session.commit()
            print("Admin created: admin@yoursheq.co.za / admin123")
    # Scheduler - daily alerts 07:00
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        sched = BackgroundScheduler(); sched.add_job(run_daily_alerts, 'cron', hour=7, minute=0); sched.start()
    except: pass
    import os
    port = int(os.environ.get("PORT", 5000))
    # debug=False for live, debug=True only on your laptop
    debug = os.environ.get("FLASK_ENV") != "production"
    app.run(debug=debug, host='0.0.0.0', port=port)