"""
Automatic Exam Room Invigilator System
=======================================
Run:  python invigilator_app.py
Open: http://localhost:5000

Admin:   admin / admin123
Teachers: teacher01 to teacher19 / teacher123

Gopalan College of Engineering and Management
Department of CSE
2025-2026 Even Semester
"""

import os, random, json, io, smtplib
from datetime import datetime, date, timedelta
from functools import wraps
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, send_file, abort)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                 Table, TableStyle, HRFlowable)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT

# ─────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "invig_secret_2025_xK9!")
# Use /tmp for Render (writable), local instance folder otherwise
import os
DB_PATH = os.environ.get("DATABASE_URL", "sqlite:////tmp/invigilator.db")
app.config["SQLALCHEMY_DATABASE_URI"] = DB_PATH
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

SMTP_HOST  = "smtp.gmail.com"
SMTP_PORT  = 587
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM = SMTP_USER
TWILIO_SID   = ""
TWILIO_TOKEN = ""
TWILIO_FROM  = ""
db = SQLAlchemy(app)

# ─────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────
EXAM_HALLS = [
    "Hall 405", "Hall 406",
    "Hall 407", "Hall 409",
    "Hall 410"
]

SUBJECTS = [
    "BCS401", "BCS402", "BCS403",
    "BCS405A", "BBOC407", "BUHK408"
]

SESSIONS = ["Morning (9:30-11:00)", "Afternoon (12:30-1:00)"]

MAX_DUTY_PER_DAY = 2

SEM_EXAM_HALLS    = ["Hall 405", "Hall 406", "Hall 407", "Hall 410"]
SEM_EXAM_SUBJECTS = ["BCS601", "BCS602", "BCS613", "BCS654", "BCS657"]
IA3_HALLS         = ["Hall 411", "Hall 107", "Hall 105"]
IA3_SUBJECTS      = ["BCS401", "BCS402", "BCS403", "BCS405", "BCOC407", "BUHK408"]

def get_exam_dates():
    return [
        date(2026, 6, 8),
        date(2026, 6, 9),
        date(2026, 6, 10),
        date(2026, 6, 11),
        date(2026, 6, 12),
    ]

EXAM_DATES = get_exam_dates()

# ─────────────────────────────────────────
# MODELS
# ─────────────────────────────────────────
class User(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    username   = db.Column(db.String(80),  unique=True, nullable=False)
    password   = db.Column(db.String(256), nullable=False)
    role       = db.Column(db.String(20),  default="teacher")
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"), nullable=True)

class Teacher(db.Model):
    id                 = db.Column(db.Integer, primary_key=True)
    name               = db.Column(db.String(120), nullable=False)
    designation        = db.Column(db.String(80),  default="Teacher")
    email              = db.Column(db.String(120), nullable=False)
    phone              = db.Column(db.String(30),  nullable=False)
    status             = db.Column(db.String(20),  default="active")
    afternoon_assigned = db.Column(db.Boolean,     default=False)
    user               = db.relationship("User", backref="teacher_ref", uselist=False,
                                         foreign_keys=[User.teacher_id])

class InvigilationDuty(db.Model):
    id                = db.Column(db.Integer, primary_key=True)
    teacher_id        = db.Column(db.Integer, db.ForeignKey("teacher.id"), nullable=False)
    relief_teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"), nullable=True)
    exam_date         = db.Column(db.String(20), nullable=False)
    session           = db.Column(db.String(50), nullable=False)
    hall              = db.Column(db.String(30), nullable=False)
    subject           = db.Column(db.String(80), nullable=False)
    is_sub            = db.Column(db.Boolean,    default=False)
    exam_type         = db.Column(db.String(20), default="Regular")
    teacher           = db.relationship("Teacher", foreign_keys=[teacher_id],  backref="duties")
    relief_teacher    = db.relationship("Teacher", foreign_keys=[relief_teacher_id], backref="relief_duties")

class HallSubject(db.Model):
    id        = db.Column(db.Integer, primary_key=True)
    exam_date = db.Column(db.String(20), nullable=False)
    session   = db.Column(db.String(50), nullable=False)
    hall      = db.Column(db.String(30), nullable=False)
    subject   = db.Column(db.String(80), nullable=False)

class LeaveRequest(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    teacher_id    = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    substitute_id = db.Column(db.Integer, db.ForeignKey("teacher.id"), nullable=True)
    leave_date    = db.Column(db.String(20))
    session       = db.Column(db.String(50))
    reason        = db.Column(db.String(255))
    notify_via    = db.Column(db.String(30))
    status        = db.Column(db.String(20), default="approved")
    created_at    = db.Column(db.DateTime,   default=datetime.utcnow)
    teacher       = db.relationship("Teacher", foreign_keys=[teacher_id],  backref="leaves")
    substitute    = db.relationship("Teacher", foreign_keys=[substitute_id])

class NotificationLog(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    icon       = db.Column(db.String(10))
    title      = db.Column(db.String(120))
    body       = db.Column(db.String(500))
    ntype      = db.Column(db.String(20))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ActivityLog(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    msg        = db.Column(db.String(300))
    level      = db.Column(db.String(20), default="info")
    created_at = db.Column(db.DateTime,   default=datetime.utcnow)

class TimetableSettings(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    start_date    = db.Column(db.String(20), default="")
    num_days      = db.Column(db.Integer,    default=5)
    skip_sunday   = db.Column(db.Boolean,    default=True)
    subjects_json = db.Column(db.Text,       default="[]")
    sessions_json = db.Column(db.Text,       default="[]")

# ─────────────────────────────────────────
# AUTH
# ─────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapped

def admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)
        return f(*args, **kwargs)
    return wrapped

def current_user():
    uid = session.get("user_id")
    return User.query.get(uid) if uid else None

# ─────────────────────────────────────────
# SCHEDULE GENERATOR
# ─────────────────────────────────────────
def generate_schedule():
    """
    FINAL FAIR SCHEDULER
    =====================
    Morning (9:30-11:00): 5 days x 5 halls x 2 teachers = 50 duties
      Slot 1: Lab Instructor (5 labs, 1 per hall per day)
      Slot 2: Regular Teacher (14 teachers, max 1 per day, fair)
    BUHK408 (12:30-1:00 PM on 12/06): 5 halls x 1 teacher = 5 duties
      Assigned to 5 teachers with least duties
    STRICT: No teacher gets 2 halls on same date + same session
    Total: 55 duties among 19 teachers
    """
    InvigilationDuty.query.delete()
    db.session.commit()

    all_teachers    = Teacher.query.filter_by(status="active").all()
    lab_instructors = [t for t in all_teachers if t.designation == "Lab Instructor"]
    reg_teachers    = [t for t in all_teachers if t.designation != "Lab Instructor"]

    if not all_teachers:
        return

    exam_dates = get_dynamic_exam_dates()

    SUBJECT_MAP = {
        "2026-06-08": "Analysis and Design of Algorithms (BCS401)",
        "2026-06-09": "Micro Controller (BCS402)",
        "2026-06-10": "Database Management Systems (BCS403)",
        "2026-06-11": "Discrete Mathematics (BCS405A)",
        "2026-06-12": "Biology for Computer Engineers (BBOC407)",
    }

    MORNING  = "Morning (9:30-11:00)"
    BUHK_SES = "Afternoon (12:30-1:00)"
    BUHK_DT  = "2026-06-12"
    BUHK_SUB = "Universal Human Values (BUHK408)"

    duty_count = {t.id: 0 for t in all_teachers}
    used_today = {}  # (teacher_id, date_str, session) -> True

    def is_free(tid, ds, ses):
        return not used_today.get((tid, ds, ses), False)

    def mark_used(tid, ds, ses):
        used_today[(tid, ds, ses)] = True

    # ── MORNING SESSION: 5 days ──────────────────────────────────────────
    for exam_date in exam_dates:
        ds      = str(exam_date)
        subject = SUBJECT_MAP.get(ds, "BCS401")

        halls = list(EXAM_HALLS)
        random.shuffle(halls)

        labs_shuffled = list(lab_instructors)
        random.shuffle(labs_shuffled)

        for i, hall in enumerate(halls):

            # ── SLOT 1: Lab Instructor ──
            lab_assigned = None
            for lab in labs_shuffled:
                if is_free(lab.id, ds, MORNING):
                    lab_assigned = lab
                    labs_shuffled.remove(lab)
                    break
            if not lab_assigned:
                lab_assigned = sorted(lab_instructors, key=lambda t: duty_count[t.id])[0]

            db.session.add(InvigilationDuty(
                teacher_id=lab_assigned.id,
                exam_date=ds, session=MORNING,
                hall=hall, subject=subject, exam_type="IA3"
            ))
            duty_count[lab_assigned.id] += 1
            mark_used(lab_assigned.id, ds, MORNING)

            # ── SLOT 2: Regular Teacher ──
            eligible = [t for t in reg_teachers if is_free(t.id, ds, MORNING)]
            if not eligible:
                eligible = sorted(reg_teachers, key=lambda t: duty_count[t.id])
            else:
                random.shuffle(eligible)
                eligible.sort(key=lambda t: duty_count[t.id])

            chosen = eligible[0]
            db.session.add(InvigilationDuty(
                teacher_id=chosen.id,
                exam_date=ds, session=MORNING,
                hall=hall, subject=subject, exam_type="IA3"
            ))
            duty_count[chosen.id] += 1
            mark_used(chosen.id, ds, MORNING)

        db.session.commit()

    # ── BUHK408: 12/06 12:30-1:00 PM — 1 teacher per hall ──────────────
    # 5 halls x 1 teacher = 5 duties
    # Pick teachers with LEAST duties, no one used twice this session
    buhk_halls = list(EXAM_HALLS)
    random.shuffle(buhk_halls)

    for hall in buhk_halls:
        eligible = [t for t in all_teachers if is_free(t.id, BUHK_DT, BUHK_SES)]
        if not eligible:
            eligible = list(all_teachers)
        random.shuffle(eligible)
        eligible.sort(key=lambda t: duty_count[t.id])
        chosen = eligible[0]

        db.session.add(InvigilationDuty(
            teacher_id=chosen.id,
            exam_date=BUHK_DT, session=BUHK_SES,
            hall=hall, subject=BUHK_SUB, exam_type="IA3"
        ))
        duty_count[chosen.id] += 1
        mark_used(chosen.id, BUHK_DT, BUHK_SES)

    db.session.commit()

    total = sum(duty_count.values())
    print(f"\n✅ Schedule generated! Total duties: {total}")
    print("── Lab Instructors (5 duties each) ──")
    for t in lab_instructors:
        print(f"   {t.name:25s} → {duty_count[t.id]} duties")
    print("── Regular Teachers (fair) ──")
    for t in sorted(reg_teachers, key=lambda x: duty_count[x.id], reverse=True):
        print(f"   {t.name:25s} → {duty_count[t.id]} duties")

    log_activity(f"Schedule generated — {total} duties, 2/hall morning + 1/hall BUHK408", "success")


def generate_combined_schedule(exam_date_str):
    duties = InvigilationDuty.query.filter_by(exam_date=exam_date_str).all()
    for d in duties:
        if "Afternoon" in d.session:
            db.session.delete(d)
    db.session.commit()

    for t in Teacher.query.all():
        t.afternoon_assigned = False
    db.session.commit()

    duty_count = {
        t.id: InvigilationDuty.query.filter_by(teacher_id=t.id).count()
        for t in Teacher.query.all()
    }
    afternoon_session = "Afternoon (2:00-5:00)"

    for i, hall in enumerate(SEM_EXAM_HALLS):
        subject  = SEM_EXAM_SUBJECTS[i % len(SEM_EXAM_SUBJECTS)]
        eligible = []
        for teacher in Teacher.query.filter_by(status="active").all():
            if LeaveRequest.query.filter_by(teacher_id=teacher.id,
               leave_date=exam_date_str, status="approved").first():
                continue
            if InvigilationDuty.query.filter_by(teacher_id=teacher.id,
               exam_date=exam_date_str, session=afternoon_session).first():
                continue
            eligible.append(teacher)
        random.shuffle(eligible)
        eligible.sort(key=lambda t: duty_count.get(t.id, 0))
        if eligible:
            selected = eligible[0]
            relief   = eligible[1] if len(eligible) > 1 else None
            db.session.add(InvigilationDuty(
                teacher_id=selected.id,
                relief_teacher_id=relief.id if relief else None,
                exam_date=exam_date_str, session=afternoon_session,
                hall=hall, subject=subject, exam_type="Semester"))
            duty_count[selected.id] = duty_count.get(selected.id, 0) + 1
            selected.afternoon_assigned = True
            db.session.commit()

    for i, hall in enumerate(IA3_HALLS):
        subject  = IA3_SUBJECTS[i % len(IA3_SUBJECTS)]
        eligible = []
        for teacher in Teacher.query.filter_by(status="active").all():
            if LeaveRequest.query.filter_by(teacher_id=teacher.id,
               leave_date=exam_date_str, status="approved").first():
                continue
            if teacher.afternoon_assigned:
                continue
            eligible.append(teacher)
        random.shuffle(eligible)
        eligible.sort(key=lambda t: duty_count.get(t.id, 0))
        if eligible:
            selected = eligible[0]
            db.session.add(InvigilationDuty(
                teacher_id=selected.id, relief_teacher_id=None,
                exam_date=exam_date_str, session=afternoon_session,
                hall=hall, subject=subject, exam_type="IA3"))
            duty_count[selected.id] = duty_count.get(selected.id, 0) + 1
            selected.afternoon_assigned = True
            db.session.commit()

    log_activity(f"Combined schedule generated for {exam_date_str}", "success")

# ─────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────
def log_activity(msg, level="info"):
    db.session.add(ActivityLog(msg=msg, level=level))
    db.session.commit()

def log_notif(icon, title, body, ntype):
    db.session.add(NotificationLog(icon=icon, title=title, body=body, ntype=ntype))
    db.session.commit()

def get_teacher_duties(teacher_id):
    return InvigilationDuty.query.filter_by(teacher_id=teacher_id)\
               .order_by(InvigilationDuty.exam_date, InvigilationDuty.session).all()

def duty_count_for_teacher(teacher_id):
    return InvigilationDuty.query.filter_by(teacher_id=teacher_id).count()

# ─────────────────────────────────────────
# PDF — INDIVIDUAL TEACHER DUTY
# ─────────────────────────────────────────
def build_duty_pdf(teacher):
    buf    = io.BytesIO()
    doc    = SimpleDocTemplate(buf, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm,  bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story  = []

    h = ParagraphStyle("h", parent=styles["Title"], fontSize=18,
                       textColor=colors.HexColor("#1e1b4b"), spaceAfter=4,
                       alignment=TA_CENTER)
    s = ParagraphStyle("s", parent=styles["Normal"], fontSize=10,
                       textColor=colors.HexColor("#6c63ff"), spaceAfter=2,
                       alignment=TA_CENTER)

    story.append(Paragraph("EXAM INVIGILATION DUTY ALLOTMENT", h))
    story.append(Paragraph("Gopalan College of Engineering and Management", s))
    story.append(Paragraph("Department of CSE — Academic Year 2025-2026", s))
    story.append(Paragraph("Invigilation Duty Certificate", s))
    story.append(HRFlowable(width="100%", thickness=2,
                            color=colors.HexColor("#6c63ff"), spaceAfter=10))

    info = [
        ["Name",         teacher.name],
        ["Designation",  teacher.designation],
        ["Email",        teacher.email],
        ["Phone",        teacher.phone],
        ["Status",       teacher.status.upper()],
        ["Total Duties", str(duty_count_for_teacher(teacher.id))],
        ["Generated",    datetime.now().strftime("%d %b %Y  %H:%M:%S")],
    ]
    t_style = TableStyle([
        ("BACKGROUND",    (0,0),(0,-1), colors.HexColor("#f0efff")),
        ("TEXTCOLOR",     (0,0),(0,-1), colors.HexColor("#1e1b4b")),
        ("FONTNAME",      (0,0),(0,-1), "Helvetica-Bold"),
        ("FONTSIZE",      (0,0),(-1,-1), 10),
        ("ROWBACKGROUNDS",(0,0),(-1,-1), [colors.white, colors.HexColor("#fafafa")]),
        ("GRID",          (0,0),(-1,-1), 0.5, colors.HexColor("#ccccdd")),
        ("TOPPADDING",    (0,0),(-1,-1), 6),
        ("BOTTOMPADDING", (0,0),(-1,-1), 6),
        ("LEFTPADDING",   (0,0),(-1,-1), 10),
    ])
    story.append(Table(info, colWidths=[4*cm, 12*cm], style=t_style))
    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=1,
                            color=colors.HexColor("#ccccdd"), spaceAfter=8))
    story.append(Paragraph("Invigilation Duty Schedule",
        ParagraphStyle("wh", parent=styles["Heading2"], fontSize=13,
                       textColor=colors.HexColor("#1e1b4b"), spaceAfter=8)))

    duties = get_teacher_duties(teacher.id)
    rows   = [["#", "Date", "Day", "Session", "Hall", "Subject", "Type"]]
    for i, d in enumerate(duties, 1):
        dt = datetime.strptime(d.exam_date, "%Y-%m-%d")
        rows.append([str(i), dt.strftime("%d %b %Y"), dt.strftime("%A"),
                     d.session, d.hall, d.subject,
                     "Substitute" if d.is_sub else "Regular"])
    if not duties:
        rows.append(["—", "No duties assigned", "", "", "", "", ""])

    sched_style = TableStyle([
        ("BACKGROUND",    (0,0), (-1,0),  colors.HexColor("#1e1b4b")),
        ("TEXTCOLOR",     (0,0), (-1,0),  colors.white),
        ("FONTNAME",      (0,0), (-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,-1), 8),
        ("ALIGN",         (0,0), (-1,-1), "CENTER"),
        ("ROWBACKGROUNDS",(0,1), (-1,-1), [colors.white, colors.HexColor("#f0efff")]),
        ("GRID",          (0,0), (-1,-1), 0.5, colors.HexColor("#ccccdd")),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
    ])
    story.append(Table(rows, colWidths=[0.8*cm,3*cm,2.5*cm,4.5*cm,2*cm,3.5*cm,2.5*cm],
                       style=sched_style))
    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=1,
                            color=colors.HexColor("#ccccdd"), spaceAfter=6))
    story.append(Paragraph(
        "System-generated document. Report to assigned hall 15 minutes before exam.",
        ParagraphStyle("note", parent=styles["Normal"],
                       fontSize=8, textColor=colors.grey, alignment=TA_CENTER)))
    doc.build(story)
    buf.seek(0)
    return buf


# ─────────────────────────────────────────
# PDF — MASTER OFFICIAL DUTY LIST
# ─────────────────────────────────────────
def build_master_pdf():
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=1.5*cm, rightMargin=1.5*cm,
                            topMargin=1.5*cm,  bottomMargin=1.5*cm)
    story = []

    DARK  = colors.HexColor("#1F4E79")
    LITE  = colors.HexColor("#D6E4F0")
    WHITE = colors.white

    def sty(name, **kw):
        return ParagraphStyle(name, **kw)

    title_sty = sty("ts", fontSize=11, fontName="Helvetica-Bold", alignment=TA_CENTER, leading=15)
    sub_sty   = sty("ss", fontSize=10, fontName="Helvetica-Bold", alignment=TA_CENTER, leading=13)
    hdr_sty   = sty("hs", fontSize=8,  fontName="Helvetica-Bold", alignment=TA_CENTER, leading=10, textColor=WHITE)
    cell_sty  = sty("cs", fontSize=9,  fontName="Helvetica",      alignment=TA_CENTER, leading=11)
    left_sty  = sty("ls", fontSize=9,  fontName="Helvetica-Bold", alignment=TA_LEFT,   leading=11)
    sign_sty  = sty("sg", fontSize=10, fontName="Helvetica",      alignment=TA_CENTER, leading=16)
    leave_sty = sty("lv", fontSize=8,  fontName="Helvetica-Bold", textColor=colors.red, alignment=TA_CENTER, leading=10)

    # Header
    story.append(Paragraph("GOPALAN COLLEGE OF ENGINEERING AND MANAGEMENT, Whitefield, Bengaluru", title_sty))
    story.append(Spacer(1, 0.15*cm))
    story.append(Paragraph("Department of Computer Science and Engineering", sub_sty))
    story.append(Paragraph("Invigilation Duty List — IA-3 Test | 4th Semester CSE | June 2026 | 2025-2026 Even Semester", sub_sty))
    story.append(Spacer(1, 0.3*cm))

    # Fetch data
    all_duties = InvigilationDuty.query.all()
    teachers   = Teacher.query.order_by(Teacher.id).all()

    MORNING_SES = "Morning (9:30-11:00)"
    BUHK_SES    = "Afternoon (12:30-1:00)"

    # All morning exam dates sorted
    morning_dates = sorted(set(
        d.exam_date for d in all_duties if d.session == MORNING_SES
    ))

    # duty_map: morning only
    duty_map      = {t.id: {d: [] for d in morning_dates} for t in teachers}
    buhk_duty_map = {t.id: [] for t in teachers}

    for duty in all_duties:
        if duty.teacher_id not in duty_map:
            continue
        hall_num = duty.hall.replace("Hall ", "")
        if duty.session == BUHK_SES:
            buhk_duty_map[duty.teacher_id].append(hall_num)
        elif duty.exam_date in duty_map[duty.teacher_id]:
            duty_map[duty.teacher_id][duty.exam_date].append(hall_num)

    SUBJ_SHORT = {
        "2026-06-08": "Analysis and Design\nof Algorithms\n(BCS401)",
        "2026-06-09": "Micro Controller\n(BCS402)",
        "2026-06-10": "Database Management\nSystems (BCS403)",
        "2026-06-11": "Discrete Mathematics\n(BCS405A)",
        "2026-06-12": "Biology for Computer\nEngineers\n(BBOC407)",
    }
    BUHK_SUBJ = "Universal\nHuman\nValue\n(BUHK408)\n12:30-1:00 PM"

    def fmt_date(ds):
        try:
            return datetime.strptime(ds, "%Y-%m-%d").strftime("%d/%m/%Y\n%A")
        except:
            return ds

    n = len(morning_dates)

    # Header rows
    hdr_row1 = (
        [Paragraph("Sl.\nNo", hdr_sty), Paragraph("Name", hdr_sty)] +
        [Paragraph(fmt_date(d), hdr_sty) for d in morning_dates] +
        [Paragraph("12/06/2026\nFriday", hdr_sty),
         Paragraph("Total", hdr_sty), Paragraph("Signa-\nture", hdr_sty)]
    )
    hdr_row2 = (
        [Paragraph("", hdr_sty), Paragraph("Timing", hdr_sty)] +
        [Paragraph("9:30AM\n11:00AM", hdr_sty) for _ in morning_dates] +
        [Paragraph("12:30PM\n1:00PM", hdr_sty),
         Paragraph("", hdr_sty), Paragraph("", hdr_sty)]
    )
    hdr_row3 = (
        [Paragraph("", hdr_sty), Paragraph("Subject", hdr_sty)] +
        [Paragraph(SUBJ_SHORT.get(d, ""), hdr_sty) for d in morning_dates] +
        [Paragraph(BUHK_SUBJ, hdr_sty),
         Paragraph("", hdr_sty), Paragraph("", hdr_sty)]
    )

    # Data rows
    data_rows = []
    leave_row_indices = []

    for idx, teacher in enumerate(teachers, 1):
        on_leave = teacher.status == "leave"
        row = [Paragraph(str(idx), cell_sty), Paragraph(teacher.name, left_sty)]
        total = 0
        for d in morning_dates:
            halls = duty_map[teacher.id].get(d, [])
            row.append(Paragraph("\n".join(halls) if halls else "", cell_sty))
            total += len(halls)
        buhk_halls = buhk_duty_map.get(teacher.id, [])
        row.append(Paragraph("\n".join(buhk_halls) if buhk_halls else "", cell_sty))
        total += len(buhk_halls)
        row.append(Paragraph(str(total) if total else "", cell_sty))
        if on_leave:
            row.append(Paragraph("Leave", leave_sty))
            leave_row_indices.append(idx + 2)
        else:
            row.append(Paragraph("", cell_sty))
        data_rows.append(row)

    all_data = [hdr_row1, hdr_row2, hdr_row3] + data_rows

    # Column widths
    PAGE_W  = landscape(A4)[0] - 3*cm
    slno_w  = 0.9*cm
    name_w  = 3.8*cm
    total_w = 1.2*cm
    sign_w  = 1.8*cm
    buhk_w  = 2.0*cm
    date_w  = min((PAGE_W - slno_w - name_w - total_w - sign_w - buhk_w) / max(n, 1), 3.2*cm)
    col_widths = [slno_w, name_w] + [date_w]*n + [buhk_w, total_w, sign_w]

    ts = TableStyle([
        ("BACKGROUND",     (0,0),  (-1,2),  DARK),
        ("TEXTCOLOR",      (0,0),  (-1,2),  WHITE),
        ("FONTNAME",       (0,0),  (-1,2),  "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0,3),  (-1,-1), [WHITE, LITE]),
        ("GRID",           (0,0),  (-1,-1), 0.5, colors.HexColor("#999999")),
        ("BOX",            (0,0),  (-1,-1), 1.2, DARK),
        ("TOPPADDING",     (0,0),  (-1,-1), 4),
        ("BOTTOMPADDING",  (0,0),  (-1,-1), 4),
        ("LEFTPADDING",    (0,0),  (-1,-1), 4),
        ("RIGHTPADDING",   (0,0),  (-1,-1), 4),
        ("VALIGN",         (0,0),  (-1,-1), "MIDDLE"),
        ("ALIGN",          (0,0),  (-1,-1), "CENTER"),
        ("ALIGN",          (1,3),  (1,-1),  "LEFT"),
        ("SPAN",           (0,0),  (0,2)),
        ("SPAN",           (1,0),  (1,2)),
        ("SPAN",           (-2,0), (-2,2)),
        ("SPAN",           (-1,0), (-1,2)),
    ])
    for row_idx in leave_row_indices:
        ts.add("TEXTCOLOR", (0, row_idx), (-1, row_idx), colors.HexColor("#999999"))

    story.append(Table(all_data, colWidths=col_widths, style=ts, repeatRows=3))
    story.append(Spacer(1, 0.5*cm))

    # Squad duty table
    story.append(Paragraph("Squad duty list for - IA Test - CSE", sub_sty))
    story.append(Spacer(1, 0.2*cm))

    sq_h1 = ([Paragraph("", hdr_sty), Paragraph("Name", hdr_sty)] +
              [Paragraph(fmt_date(d), hdr_sty) for d in morning_dates] +
              [Paragraph("Total", hdr_sty), Paragraph("Signature", hdr_sty)])
    sq_h2 = ([Paragraph("", hdr_sty), Paragraph("Timing", hdr_sty)] +
              [Paragraph("9:30AM\n11:00AM", hdr_sty) for _ in morning_dates] +
              [Paragraph("", hdr_sty), Paragraph("", hdr_sty)])
    sq_row = ([Paragraph("", cell_sty), Paragraph("Dr. Swathi Y", left_sty)] +
               [Paragraph("1", cell_sty) for _ in morning_dates] +
               [Paragraph(str(n), cell_sty), Paragraph("", cell_sty)])

    sq_col_widths = [slno_w, name_w] + [date_w]*n + [total_w, sign_w]
    story.append(Table([sq_h1, sq_h2, sq_row], colWidths=sq_col_widths,
                       style=TableStyle([
                           ("BACKGROUND",    (0,0), (-1,1), DARK),
                           ("TEXTCOLOR",     (0,0), (-1,1), WHITE),
                           ("GRID",          (0,0), (-1,-1), 0.5, colors.HexColor("#999999")),
                           ("BOX",           (0,0), (-1,-1), 1.2, DARK),
                           ("TOPPADDING",    (0,0), (-1,-1), 5),
                           ("BOTTOMPADDING", (0,0), (-1,-1), 5),
                           ("LEFTPADDING",   (0,0), (-1,-1), 4),
                           ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
                           ("ALIGN",         (0,0), (-1,-1), "CENTER"),
                           ("ALIGN",         (1,0), (1,-1),  "LEFT"),
                           ("SPAN",          (0,0), (0,1)),
                           ("SPAN",          (1,0), (1,1)),
                           ("SPAN",          (-2,0),(-2,1)),
                           ("SPAN",          (-1,0),(-1,1)),
                       ])))
    story.append(Spacer(1, 1.2*cm))

    # Signatures
    avail_w = landscape(A4)[0] - 3*cm
    gap_w   = (avail_w - 15*cm) / 2
    sig_data = [[
        Paragraph("Mrs. Anupama P V\nIA Co-ordinator\n\n\n_______________________", sign_sty),
        Paragraph("", sign_sty),
        Paragraph("Dr. Swathi Y\nHoD / CSE\n\n\n_______________________", sign_sty),
        Paragraph("", sign_sty),
        Paragraph("Dr. Arun Vikas Singh\nPrincipal\n\n\n_______________________", sign_sty),
    ]]
    story.append(Table(sig_data, colWidths=[5*cm, gap_w, 5*cm, gap_w, 5*cm],
                       style=TableStyle([
                           ("ALIGN",  (0,0), (-1,-1), "CENTER"),
                           ("VALIGN", (0,0), (-1,-1), "BOTTOM"),
                       ])))
    doc.build(story)
    buf.seek(0)
    return buf


# ─────────────────────────────────────────
# EMAIL / SMS
# ─────────────────────────────────────────
def send_email(to_email, subject, body, pdf_buf=None, pdf_name="duty.pdf"):
    if not SMTP_USER:
        log_notif("📧", f"Email (simulated) → {to_email}", subject, "email")
        return True
    try:
        msg = MIMEMultipart()
        msg["From"] = SMTP_FROM; msg["To"] = to_email; msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        if pdf_buf:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(pdf_buf.read())
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", f'attachment; filename="{pdf_name}"')
            msg.attach(part)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as srv:
            srv.starttls(); srv.login(SMTP_USER, SMTP_PASS); srv.send_message(msg)
        log_notif("📧", f"Email sent → {to_email}", subject, "email")
        return True
    except Exception as e:
        log_notif("❌", f"Email FAILED → {to_email}", str(e), "email")
        return False

def send_sms(phone, message):
    if not TWILIO_SID:
        log_notif("📱", f"SMS (simulated) → {phone}", message[:100], "sms")
        return True
    try:
        from twilio.rest import Client
        Client(TWILIO_SID, TWILIO_TOKEN).messages.create(body=message, from_=TWILIO_FROM, to=phone)
        log_notif("📱", f"SMS sent → {phone}", message[:100], "sms")
        return True
    except Exception as e:
        log_notif("❌", f"SMS FAILED → {phone}", str(e), "sms")
        return False

def notify_teacher(teacher, channel="both"):
    pdf  = build_duty_pdf(teacher)
    subj = f"Invigilation Duty Allotment – {teacher.name}"
    body = (f"Dear {teacher.name},\n\nYour invigilation duty schedule is attached.\n"
            f"Total duties: {duty_count_for_teacher(teacher.id)}\n"
            f"Please report to your assigned hall 15 minutes before the exam.\n\n"
            f"Regards,\nExam Controller\nGopalan College of Engineering and Management")
    sms  = f"Hi {teacher.name}, your invigilation duty is assigned. Login at http://localhost:5000. -ExamCtrl"
    if channel in ("email", "both"):
        send_email(teacher.email, subj, body, pdf, f"Duty_{teacher.name.replace(' ','_')}.pdf")
    if channel in ("sms", "both"):
        send_sms(teacher.phone, sms)
    log_notif("📄", f"PDF – {teacher.name}", f"Duty allotment PDF generated for {teacher.name}", "pdf")


# ─────────────────────────────────────────
# SETTINGS HELPERS
# ─────────────────────────────────────────
def get_settings():
    with app.app_context():
        s = TimetableSettings.query.first()
        if not s:
            return {"start_date":"2026-06-08","num_days":5,"skip_sunday":True,
                    "subjects":SUBJECTS,"sessions":SESSIONS}
        subjects = json.loads(s.subjects_json) if s.subjects_json and s.subjects_json != "[]" else SUBJECTS
        sessions = json.loads(s.sessions_json) if s.sessions_json and s.sessions_json != "[]" else SESSIONS
        return {"start_date": s.start_date or "2026-06-08",
                "num_days": s.num_days or 5,
                "skip_sunday": s.skip_sunday if s.skip_sunday is not None else True,
                "subjects": subjects, "sessions": sessions}

def get_dynamic_exam_dates():
    s = get_settings()
    try:
        start = datetime.strptime(s["start_date"], "%Y-%m-%d").date()
    except:
        start = date(2026, 6, 8)
    dates = []
    d = start
    while len(dates) < s["num_days"]:
        if not s["skip_sunday"] or d.weekday() != 6:
            dates.append(d)
        d += timedelta(days=1)
    return dates


# ─────────────────────────────────────────
# SEED DATA
# ─────────────────────────────────────────
SAMPLE_TEACHERS = [
    ("Mr. Vinay G",       "Teacher",        "+91 98765 10001", "vinayg@gmail.com"),
    ("Mr. Subhramanya",   "Teacher",        "+91 98765 10002", "subhramanya@gmail.com"),
    ("Mr. Kartheek",      "Teacher",        "+91 98765 10003", "kartheek@gmail.com"),
    ("Dr. Kiran",         "Teacher",        "+91 98765 10004", "kiran@gmail.com"),
    ("Dr. Poorani",       "Teacher",        "+91 98765 10005", "poorani@gmail.com"),
    ("Mrs. Praveena",     "Teacher",        "+91 98765 10006", "praveena@gmail.com"),
    ("Mrs. Archana",      "Teacher",        "+91 98765 10007", "archana@gmail.com"),
    ("Mrs. Sumanjali",    "Teacher",        "+91 98765 10008", "sumanjali@gmail.com"),
    ("Mrs. Poornamathi",  "Teacher",        "+91 98765 10009", "poornamathi@gmail.com"),
    ("Mrs. Dhanashri",    "Teacher",        "+91 98765 10010", "dhanashri@gmail.com"),
    ("Mr. Ranganath",     "Teacher",        "+91 98765 10011", "ranganath@gmail.com"),
    ("Mrs. Shwetha",      "Teacher",        "+91 98765 10012", "shwetha@gmail.com"),
    ("Mrs. Kavitha",      "Teacher",        "+91 98765 10013", "kavitha@gmail.com"),
    ("Mrs. Nainci Gupta", "Teacher",        "+91 98765 10014", "nainci@gmail.com"),
    ("Mrs. Priya",        "Lab Instructor", "+91 98765 10015", "priya@gmail.com"),
    ("Mr. Ramu",          "Lab Instructor", "+91 98765 10016", "ramu@gmail.com"),
    ("Mr. Raghavendra",   "Lab Instructor", "+91 98765 10017", "raghavendra@gmail.com"),
    ("Mr. Praveen",       "Lab Instructor", "+91 98765 10018", "praveen@gmail.com"),
    ("Mr. Yogesh",        "Lab Instructor", "+91 98765 10019", "yogesh@gmail.com"),
]

def seed_db():
    with app.app_context():
        db.create_all()
        if User.query.count() == 0:
            db.session.add(User(username="admin",
                                password=generate_password_hash("admin123"),
                                role="admin"))
            for idx, (name, desig, phone, email) in enumerate(SAMPLE_TEACHERS):
                t = Teacher(name=name, designation=desig, email=email, phone=phone)
                db.session.add(t)
                db.session.flush()
                db.session.add(User(username=f"teacher{idx+1:02d}",
                                    password=generate_password_hash("teacher123"),
                                    role="teacher", teacher_id=t.id))
            db.session.commit()
            generate_schedule()
            print("✅ DB seeded fresh.")
        else:
            print("🔄 Updating teacher data and regenerating schedule...")
            for idx, (name, desig, phone, email) in enumerate(SAMPLE_TEACHERS):
                t = Teacher.query.filter_by(id=idx+1).first()
                if t:
                    t.name = name; t.designation = desig
                    t.email = email; t.phone = phone
            db.session.commit()
            generate_schedule()
            print("✅ Updated and schedule regenerated!")
        print("   Admin:    admin / admin123")
        print("   Teachers: teacher01-19 / teacher123")
        print("   Master PDF: http://localhost:5000/pdf/master")


# ─────────────────────────────────────────
# ROUTES
# ─────────────────────────────────────────
@app.route("/", methods=["GET","POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        u = User.query.filter_by(username=request.form.get("username","").strip()).first()
        if u and check_password_hash(u.password, request.form.get("password","")):
            session.update({"user_id":u.id,"role":u.role,"uname":u.username})
            log_activity(f"{'Admin' if u.role=='admin' else 'Teacher'} '{u.username}' signed in","success")
            return redirect(url_for("dashboard"))
        error = "Invalid username or password."
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    user     = current_user()
    is_admin = user.role == "admin"
    teachers = Teacher.query.all()
    active   = [t for t in teachers if t.status=="active"]
    on_leave = [t for t in teachers if t.status=="leave"]
    total_duties = InvigilationDuty.query.count()
    leaves   = LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).limit(5).all()
    activities = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
    today_str  = str(date.today())
    if not is_admin and user.teacher_id:
        teacher      = Teacher.query.get(user.teacher_id)
        my_duties    = get_teacher_duties(user.teacher_id)
        today_duties = InvigilationDuty.query.filter_by(
                           teacher_id=user.teacher_id, exam_date=today_str)\
                           .order_by(InvigilationDuty.session).all()
        all_duties   = my_duties
    else:
        teacher      = None; my_duties = []
        today_duties = InvigilationDuty.query.filter_by(exam_date=today_str)\
                           .order_by(InvigilationDuty.session, InvigilationDuty.hall).all()
        all_duties   = []
    duty_dist = []
    if is_admin:
        for t in teachers:
            cnt = InvigilationDuty.query.filter_by(teacher_id=t.id).count()
            duty_dist.append({"name":t.name,"count":cnt,"designation":t.designation})
        duty_dist.sort(key=lambda x: -x["count"])
    s = get_settings()
    return render_template("dashboard.html",
        user=user, is_admin=is_admin, teacher=teacher, my_duties=my_duties,
        teachers=teachers, active=active, on_leave=on_leave,
        total_duties=total_duties, leaves=leaves, activities=activities,
        today_duties=today_duties, duty_dist=duty_dist, all_duties=all_duties,
        exam_dates=get_dynamic_exam_dates(), sessions=s["sessions"],
        subjects=s["subjects"], halls=EXAM_HALLS)

@app.route("/profile")
@login_required
def profile():
    user    = current_user()
    teacher = Teacher.query.get(user.teacher_id) if user.teacher_id else None
    duties  = get_teacher_duties(teacher.id) if teacher else []
    return render_template("profile.html", user=user, is_admin=user.role=="admin",
                           teacher=teacher, duties=duties)

@app.route("/timetable")
@login_required
def timetable():
    user = current_user()
    timetable_data = {}
    exam_dates = get_dynamic_exam_dates()
    for d in exam_dates:
        ds = str(d)
        timetable_data[ds] = {}
        for s in SESSIONS:
            duties = InvigilationDuty.query.filter_by(exam_date=ds, session=s)\
                         .order_by(InvigilationDuty.hall).all()
            timetable_data[ds][s] = duties
    return render_template('timetable.html', user=user, is_admin=user.role=="admin",
        timetable_data=timetable_data, exam_dates=exam_dates,
        sessions=SESSIONS, subjects=SUBJECTS)

@app.route("/teachers")
@login_required
def teachers_page():
    user = current_user()
    teachers = Teacher.query.all()
    teacher_duties = {t.id: get_teacher_duties(t.id) for t in teachers}
    return render_template("teachers.html", user=user, is_admin=user.role=="admin",
                           teachers=teachers, teacher_duties=teacher_duties)

@app.route("/teachers/add", methods=["POST"])
@login_required
@admin_required
def add_teacher():
    name=request.form.get("name","").strip(); desig=request.form.get("designation","Teacher").strip()
    email=request.form.get("email","").strip(); phone=request.form.get("phone","").strip()
    uname=request.form.get("username","").strip(); pwd=request.form.get("password","").strip()
    if not all([name,email,phone,uname,pwd]):
        flash("All fields are required.","error"); return redirect(url_for("teachers_page"))
    if User.query.filter_by(username=uname).first():
        flash("Username already exists.","error"); return redirect(url_for("teachers_page"))
    t = Teacher(name=name, designation=desig, email=email, phone=phone)
    db.session.add(t); db.session.flush()
    db.session.add(User(username=uname, password=generate_password_hash(pwd),
                        role="teacher", teacher_id=t.id))
    db.session.commit()
    log_activity(f"Teacher added: {name}","success")
    flash(f"'{name}' added! Re-generate schedule to include them.","success")
    return redirect(url_for("teachers_page"))

@app.route("/teachers/delete/<int:tid>", methods=["POST"])
@login_required
@admin_required
def delete_teacher(tid):
    t = Teacher.query.get_or_404(tid)
    InvigilationDuty.query.filter_by(teacher_id=tid).delete()
    if t.user: db.session.delete(t.user)
    db.session.delete(t); db.session.commit()
    log_activity(f"Teacher deleted: {t.name}","warn")
    flash(f"'{t.name}' removed.","info")
    return redirect(url_for("teachers_page"))

@app.route("/schedule/regenerate", methods=["POST"])
@login_required
@admin_required
def regenerate_schedule():
    generate_schedule()
    flash("Invigilation schedule regenerated!","success")
    return redirect(url_for("timetable"))

@app.route("/schedule/combined", methods=["POST"])
@login_required
@admin_required
def schedule_combined():
    exam_date = request.form.get("exam_date","")
    if not exam_date:
        flash("Please select an exam date.","error"); return redirect(url_for("dashboard"))
    generate_combined_schedule(exam_date)
    flash(f"Combined schedule generated for {exam_date}!","success")
    return redirect(url_for("timetable"))

@app.route("/leave", methods=["GET","POST"])
@login_required
def leave_page():
    user=current_user(); is_admin=user.role=="admin"
    teachers=Teacher.query.all()
    if request.method == "POST":
        tid=int(request.form.get("teacher_id", user.teacher_id or 0))
        leave_date=request.form.get("leave_date",str(date.today()))
        sess=request.form.get("session","All Sessions")
        reason=request.form.get("reason","Emergency").strip()
        notify_via=request.form.get("notify_via","both")
        teacher=Teacher.query.get(tid)
        if not teacher:
            flash("Teacher not found.","error"); return redirect(url_for("leave_page"))
        available=Teacher.query.filter(Teacher.id!=tid,Teacher.status=="active").all()
        if not available:
            flash("No available substitutes!","error"); return redirect(url_for("leave_page"))
        sub=min(available,key=lambda t:InvigilationDuty.query.filter_by(
            teacher_id=t.id,exam_date=leave_date).count())
        duties_to_cover=InvigilationDuty.query.filter_by(teacher_id=tid,exam_date=leave_date)
        if sess!="All Sessions": duties_to_cover=duties_to_cover.filter_by(session=sess)
        for d in duties_to_cover.all():
            d.teacher_id=sub.id; d.is_sub=True
        teacher.status="leave"
        db.session.add(LeaveRequest(teacher_id=tid,substitute_id=sub.id,
            leave_date=leave_date,session=sess,reason=reason,notify_via=notify_via,status="approved"))
        db.session.commit()
        log_activity(f"Leave: {teacher.name} → sub: {sub.name} on {leave_date}","warn")
        notify_teacher(sub,notify_via)
        send_email(teacher.email,"Leave Confirmation",
            f"Dear {teacher.name},\n\nLeave on {leave_date} approved.\n{sub.name} covers duties.\n\nExam Controller")
        flash(f"Leave approved! {sub.name} assigned as substitute.","success")
        return redirect(url_for("leave_page"))
    leave_requests=LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).all()
    cfg=get_settings()
    return render_template("leave.html",user=user,is_admin=is_admin,
        teachers=teachers,leave_requests=leave_requests,
        sessions=cfg["sessions"],exam_dates=[str(d) for d in get_dynamic_exam_dates()],
        today=str(date.today()))

@app.route("/leave/reject/<int:lid>")
@login_required
@admin_required
def reject_leave(lid):
    lr=LeaveRequest.query.get_or_404(lid)
    t=Teacher.query.get(lr.teacher_id)
    if t: t.status="active"
    lr.status="rejected"; db.session.commit()
    flash("Leave reversed.","info"); return redirect(url_for("leave_page"))

@app.route("/notifications")
@login_required
@admin_required
def notifications_page():
    notifs=NotificationLog.query.order_by(NotificationLog.created_at.desc()).all()
    return render_template("notifications.html",user=current_user(),is_admin=True,notifs=notifs)

@app.route("/notifications/clear",methods=["POST"])
@login_required
@admin_required
def clear_notifications():
    NotificationLog.query.delete(); db.session.commit()
    flash("Log cleared.","info"); return redirect(url_for("notifications_page"))

@app.route("/notifications/send_all",methods=["POST"])
@login_required
@admin_required
def send_all_notifications():
    for t in Teacher.query.all(): notify_teacher(t,"both")
    log_activity("All teachers notified","success")
    flash("All duty PDFs dispatched!","success")
    return redirect(url_for("notifications_page"))

@app.route("/pdf/<int:tid>")
@login_required
def download_pdf(tid):
    user=current_user()
    if user.role=="teacher" and user.teacher_id!=tid: abort(403)
    teacher=Teacher.query.get_or_404(tid)
    buf=build_duty_pdf(teacher)
    log_notif("📄",f"PDF Downloaded – {teacher.name}",f"Duty PDF downloaded for {teacher.name}","pdf")
    return send_file(buf,as_attachment=True,
                     download_name=f"Duty_{teacher.name.replace(' ','_')}.pdf",
                     mimetype="application/pdf")

@app.route("/pdf/send/<int:tid>",methods=["POST"])
@login_required
@admin_required
def send_pdf(tid):
    teacher=Teacher.query.get_or_404(tid)
    notify_teacher(teacher,request.form.get("channel","both"))
    flash(f"Duty allotment sent to {teacher.name}!","success")
    return redirect(url_for("teachers_page"))

@app.route("/pdf/master")
@login_required
@admin_required
def download_master_pdf():
    buf=build_master_pdf()
    log_notif("📋","Master PDF Downloaded","Official invigilation duty list PDF generated","pdf")
    return send_file(buf,as_attachment=True,
                     download_name="Invigilation_Duty_List_Official.pdf",
                     mimetype="application/pdf")

@app.route("/api/today")
@login_required
def api_today():
    today_str=str(date.today()); data=[]
    for hall in EXAM_HALLS:
        for sess in SESSIONS:
            d=InvigilationDuty.query.filter_by(exam_date=today_str,session=sess,hall=hall).first()
            data.append({"hall":hall,"session":sess,
                         "teacher":d.teacher.name if d else "Unassigned",
                         "subject":d.subject if d else "—",
                         "is_sub":d.is_sub if d else False})
    return jsonify(data)

@app.errorhandler(403)
def forbidden(e): return render_template("403.html"),403

@app.errorhandler(404)
def not_found(e): return render_template("404.html"),404

@app.template_filter("timeago")
def timeago(dt):
    if not dt: return ""
    s=(datetime.utcnow()-dt).total_seconds()
    if s<60: return "just now"
    if s<3600: return f"{int(s//60)}m ago"
    if s<86400: return f"{int(s//3600)}h ago"
    return dt.strftime("%d %b %Y")

@app.template_filter("dateformat")
def dateformat(s):
    try: return datetime.strptime(str(s),"%Y-%m-%d").strftime("%d %b %Y")
    except: return str(s)

@app.template_filter("dayname")
def dayname(s):
    try: return datetime.strptime(str(s),"%Y-%m-%d").strftime("%A")
    except: return ""

@app.context_processor
def inject_globals():
    return {"current_user":current_user,"now":datetime.now()}

@app.route("/settings")
@login_required
@admin_required
def settings_page():
    s=get_settings(); dates=get_dynamic_exam_dates()
    return render_template("settings.html",user=current_user(),is_admin=True,
        settings=s,exam_dates=dates,subjects=s["subjects"],sessions=s["sessions"])

@app.route("/settings/dates",methods=["POST"])
@login_required
@admin_required
def save_dates():
    start_date=request.form.get("start_date","2026-06-08")
    num_days=int(request.form.get("num_days",5))
    skip_sunday=request.form.get("skip_sunday","yes")=="yes"
    s=TimetableSettings.query.first()
    if not s: s=TimetableSettings(); db.session.add(s)
    s.start_date=start_date; s.num_days=num_days; s.skip_sunday=skip_sunday
    db.session.commit()
    log_activity(f"Exam dates updated: start {start_date}, {num_days} days","success")
    flash("Exam dates saved! Click Re-generate to apply.","success")
    return redirect(url_for("settings_page"))

@app.route("/settings/hall_subjects",methods=["GET","POST"])
@login_required
@admin_required
def hall_subjects_page():
    cfg=get_settings(); sessions=cfg["sessions"]; subjects=cfg["subjects"]; halls=EXAM_HALLS
    all_exam_dates=get_dynamic_exam_dates()
    selected_date=request.args.get("selected_date") or (str(all_exam_dates[0]) if all_exam_dates else None)
    if request.method=="POST":
        exam_date=request.form.get("exam_date"); session_name=request.form.get("session_name")
        HallSubject.query.filter_by(exam_date=exam_date,session=session_name).delete()
        for hall in halls:
            subj=request.form.get(f"subject_{hall}","").strip()
            if subj: db.session.add(HallSubject(exam_date=exam_date,session=session_name,hall=hall,subject=subj))
        db.session.commit()
        for hall in halls:
            subj=request.form.get(f"subject_{hall}","").strip()
            if subj:
                duty=InvigilationDuty.query.filter_by(exam_date=exam_date,session=session_name,hall=hall).first()
                if duty: duty.subject=subj
        db.session.commit()
        flash("Hall subjects saved!","success")
        return redirect(url_for("hall_subjects_page",selected_date=exam_date))
    hall_subj_map={}
    if selected_date:
        hall_subj_map[selected_date]={}
        for sess in sessions:
            hall_subj_map[selected_date][sess]={}
            for hall in halls:
                hs=HallSubject.query.filter_by(exam_date=selected_date,session=sess,hall=hall).first()
                if not hs:
                    duty=InvigilationDuty.query.filter_by(exam_date=selected_date,session=sess,hall=hall).first()
                    hall_subj_map[selected_date][sess][hall]=duty.subject if duty else (subjects[0] if subjects else "BCS601")
                else:
                    hall_subj_map[selected_date][sess][hall]=hs.subject
    import calendar
    from collections import defaultdict
    sel_year=int(request.args.get("year",date.today().year))
    sel_month=int(request.args.get("month",date.today().month))
    date_tree=defaultdict(lambda:defaultdict(list))
    for day in range(1,calendar.monthrange(sel_year,sel_month)[1]+1):
        try:
            d=date(sel_year,sel_month,day)
            if d.weekday()!=6: date_tree[sel_year][sel_month].append(day)
        except: pass
    return render_template("hall_subjects.html",user=current_user(),is_admin=True,
        all_exam_dates=all_exam_dates,selected_date=selected_date,
        sessions=sessions,subjects=subjects,halls=halls,hall_subj_map=hall_subj_map,
        sel_year=sel_year,sel_month=sel_month,
        date_tree=dict({y:dict(m) for y,m in date_tree.items()}))

@app.route("/settings/subjects",methods=["POST"])
@login_required
@admin_required
def save_subjects():
    subjects=[request.form.get(f"subject_{i}","").strip() for i in range(8)]
    subjects=[s for s in subjects if s]
    s=TimetableSettings.query.first()
    if not s: s=TimetableSettings(); db.session.add(s)
    s.subjects_json=json.dumps(subjects); db.session.commit()
    flash("Subjects saved!","success"); return redirect(url_for("settings_page"))

@app.route("/settings/sessions",methods=["POST"])
@login_required
@admin_required
def save_sessions():
    session_1=request.form.get("session_1","Morning (9:30-11:00)").strip()
    session_2=request.form.get("session_2","").strip()
    sessions=[session_1]
    if session_2: sessions.append(session_2)
    s=TimetableSettings.query.first()
    if not s: s=TimetableSettings(); db.session.add(s)
    s.sessions_json=json.dumps(sessions); db.session.commit()
    flash("Sessions saved!","success"); return redirect(url_for("settings_page"))

# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────
# Set up the database on every start, including under gunicorn
seed_db()

if __name__ == "__main__":
    print("🚀 Invigilator System → http://localhost:5000")
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))