# Exam Invigilator System

A Flask web app that automatically allocates exam invigilation duties, built for the Department of CSE, Gopalan College of Engineering and Management.

## Features

- Automatic duty schedule that spreads work fairly across teachers
- Separate admin and teacher logins
- Manage invigilators, exam dates, sessions, halls and subjects
- Leave requests
- Duty lists as PDF (per teacher and a master list)
- Email notifications (needs SMTP settings)

## Tech stack

Python, Flask, SQLAlchemy, SQLite, ReportLab, HTML/CSS/JavaScript. Deployed on Render.

## Run locally

```bash
git clone https://github.com/hmpoorvika05-ctrl/invigilator-system.git
cd invigilator-system
pip install -r requirements.txt
python invigilator_app.py
```

Open http://localhost:5000

## Environment variables

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Secures login sessions |
| `DATABASE_URL` | Database location (default: SQLite in `/tmp`) |
| `SMTP_USER` | Gmail address for sending emails |
| `SMTP_PASS` | Gmail app password |

## Limitation

The default database is stored in `/tmp`, so data can be lost when the server restarts or redeploys.
