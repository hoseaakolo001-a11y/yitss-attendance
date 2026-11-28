from flask import Flask, request, redirect, session, jsonify, Response, send_file
import sqlite3, csv, io, os, qrcode, zipfile
from datetime import datetime, time, timedelta, timezone

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None

app = Flask(__name__)
app.secret_key = "yitss_akolo_hosea_secure_2026"

SCHOOL_NAME, ADMIN_USER, ADMIN_PASS, SCANNER_PIN = "YITSS", "admin", "yitss2026", "1234"
WAT = timezone(timedelta(hours=1))
LATE_CUTOFF = time(7, 30, 0)
CLASSES = ["JSS1 A","JSS1 B","JSS2 A","JSS2 B","JSS3 A","JSS3 B","SS1 A","SS1 B","SS2 A","SS2 B","SS3 A"]
os.makedirs("qr_cards", exist_ok=True)
DATABASE_URL = os.environ.get("DATABASE_URL")

class DBWrapper:
    def __init__(self):
        if DATABASE_URL and psycopg2:
            self.conn = psycopg2.connect(DATABASE_URL)
            self.pg = True
        else:
            self.conn = sqlite3.connect("yitss_attendance.db")
            self.conn.row_factory = sqlite3.Row
            self.pg = False
    def __enter__(self): return self
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None: self.conn.commit()
        self.conn.close()
    def execute(self, sql, params=()):
        if self.pg:
            sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY").replace("INSERT OR REPLACE INTO students VALUES (?,?,?)", "INSERT INTO students VALUES (%s,%s,%s) ON CONFLICT (student_id) DO UPDATE SET name=EXCLUDED.name, student_class=EXCLUDED.student_class").replace("?", "%s")
            cur = self.conn.cursor(cursor_factory=RealDictCursor)
        else:
            cur = self.conn.cursor()
        cur.execute(sql, params)
        return cur

def db(): return DBWrapper()

with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, student_id TEXT, name TEXT, student_class TEXT, action TEXT, scan_time TEXT, status TEXT, scanner_room TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS students (student_id TEXT PRIMARY KEY, name TEXT, student_class TEXT)")

@app.route("/manifest.json")
def manifest():
    return jsonify({"name":"YITSS Smart QR Attendance","short_name":"YITSS Scanner","start_url":"/","display":"standalone","background_color":"#090d16","theme_color":"#0284c7","icons":[{"src":"https://flaticon.com","sizes":"512x512","type":"image/png"}]})

CSS = """<meta name="viewport" content="width=device-width,initial-scale=1.0"><link rel="manifest" href="/manifest.json"><meta name="theme-color" content="#0284c7"><style>body{font-family:system-ui;background:#090d16;color:#f8fafc;margin:0;padding:16px}.card{background:#111827;border:1px solid #1f2937;border-radius:14px;padding:18px;margin-bottom:16px}input,select{width:100%;box-sizing:border-box;padding:11px;border-radius:8px;border:1px solid #374151;background:#090d16;color:#fff;margin-bottom:10px}button,.btn{background:#0284c7;color:#fff;font-weight:700;border:none;padding:11px 16px;border-radius:8px;cursor:pointer;text-decoration:none;display:inline-block;font-size:14px}.btn-green{background:#16a34a}.btn-dark{background:#374151}table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:10px 8px;border-bottom:1px solid #1f2937;text-align:left}.EARLY{color:#4ade80;font-weight:700}.LATE{color:#f87171;font-weight:700}.DEPARTED{color:#38bdf8;font-weight:700}footer{text-align:center;color:#6b7280;margin-top:24px;font-size:13px}#inst{display:none;background:#0c4a6e;border:1px solid #0284c7;padding:12px;border-radius:10px;margin-bottom:14px;justify-content:space-between;align-items:center}</style><script>let dp;window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();dp=e;if(document.getElementById('inst'))inst.style.display='flex'});function installApp(){if(dp){dp.prompt();dp=null}}</script>"""

@app.route("/", methods=["GET","POST"])
def home():
    err = ""
    if request.method == "POST":
        if request.form.get("role") == "admin" and request.form.get("u") == ADMIN_USER and request.form.get("p") == ADMIN_PASS:
            session["admin"] = True; return redirect("/dashboard")
        elif request.form.get("role") == "scanner" and request.form.get("pin") == SCANNER_PIN:
            session["scanner_room"] = request.form.get("room"); return redirect("/scanner")
        err = "Invalid login or Scanner PIN"
    opts = "".join([f"<option value='{c}'>{c}</option>" for c in CLASSES])
    return f"<!doctype html><html><head><title>{SCHOOL_NAME} Attendance</title>{CSS}</head><body style='max-width:440px;margin:auto;padding-top:20px'><div id='inst'><span><b>Install {SCHOOL_NAME} App</b><br><small>Download to phone/PC</small></span><button onclick='installApp()'>Download</button></div><div style='text-align:center;margin-bottom:18px'><h1 style='margin:0;color:#38bdf8'>{SCHOOL_NAME} ATTENDANCE</h1><small style='color:#9ca3af'>JSS1 A–B • JSS2 A–B • JSS3 A–B • SS1 A–B • SS2 A–B • SS3 A</small></div>{f'<div class=\"card\" style=\"border-color:#ef4444;color:#fca5a5\">{err}</div>' if err else ''}<div class='card'><h3 style='margin-top:0;color:#4ade80'>📷 Classroom Mini Scanner</h3><form method='POST'><input type='hidden' name='role' value='scanner'><select name='room'>{opts}</select><input type='password' name='pin' placeholder='Scanner PIN (1234)' required><button class='btn-green' style='width:100%'>Open Mini QR Scanner</button></form></div><div class='card'><h3 style='margin-top:0;color:#38bdf8'>🔐 Admin Dashboard</h3><form method='POST'><input type='hidden' name='role' value='admin'><input name='u' placeholder='Admin Username' required><input name='p' type='password' placeholder='Admin Password' required><button style='width:100%'>Sign In</button></form></div><footer>Created by <b style='color:#38bdf8'>Akolo Hosea</b> • {SCHOOL_NAME}</footer></body></html>"

@app.route("/scanner")
def scanner():
    room = session.get("scanner_room")
    if not room: return redirect("/")
    return f"""<!doctype html><html><head><title>{SCHOOL_NAME} Scanner ({room})</title>{CSS}</head>
    <body style="max-width:500px;margin:auto;text-align:center">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <span style="font-weight:800;color:#38bdf8">{SCHOOL_NAME} • {room}</span>
        <a href="/logout" class="btn btn-dark" style="padding:6px 12px">Exit</a>
      </div>
      <div class="card">
        <button id="startBtn" onclick="startCam()" class="btn-green" style="width:100%;margin-bottom:12px">📷 Turn On Camera</button>
        <video id="vid" playsinline style="width:100%;max-height:280px;background:#000;border-radius:10px;display:none"></video>
        <div id="res" style="margin-top:14px;padding:14px;border-radius:10px;background:#1f2937;font-weight:700">Tap 'Turn On Camera' above to begin scanning</div>
      </div>
      <footer>Created by <b style="color:#38bdf8">Akolo Hosea</b></footer>
      <script>
        let busy = false;
        const vid = document.getElementById('vid'), res = document.getElementById('res');
        async function startCam() {{
          try {{
            const stream = await navigator.mediaDevices.getUserMedia({{ video: {{ facingMode: "environment" }} }});
            vid.srcObject = stream;
            await vid.play();
            vid.style.display = 'block';
            document.getElementById('startBtn').style.display = 'none';
            if (!('BarcodeDetector' in window)) {{
              res.style.background = '#92400e';
              res.innerHTML = "⚠️ Camera is on, but please open this link in Google Chrome or Edge to scan QR codes.";
              return;
            }}
            res.innerHTML = "Ready! Hold student QR code in front of camera...";
            const detector = new BarcodeDetector({{ formats: ['qr_code'] }});
            async function tick() {{
              if (vid.readyState === vid.HAVE_ENOUGH_DATA && !busy) {{
                const found = await detector.detect(vid);
                if (found.length) {{
                  busy = true;
                  fetch('/api/scan', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}},
                    body: JSON.stringify({{ qr: found[0].rawValue, room: "{room}" }})
                  }}).then(r => r.json()).then(d => {{
                    res.style.background = d.ok ? (d.status === 'LATE' ? '#991b1b' : '#166534') : '#7f1d1d';
                    res.innerHTML = d.msg;
                    setTimeout(() => busy = false, 3500);
                  }});
                }}
              }}
              requestAnimationFrame(tick);
            }}
            requestAnimationFrame(tick);
          }} catch (e) {{
            res.style.background = '#7f1d1d';
            res.innerHTML = "❌ Camera Error: " + e.message;
          }}
        }}
      </script>
    </body></html>"""

@app.route("/api/scan", methods=["POST"])
def api_scan():
    p = request.get_json() or {}
    try: sid, name, scls = p.get("qr","").strip().split("|")
    except ValueError: return jsonify({"ok":False,"msg":"❌ Invalid QR Code"})
    if scls not in CLASSES: return jsonify({"ok":False,"msg":f"❌ Invalid Class: {scls}"})
    now = datetime.now(WAT); d_str, t_str = now.strftime("%Y-%m-%d"), now.strftime("%I:%M:%S %p")
    with db() as c:
        arr = c.execute("SELECT id FROM logs WHERE date=? AND student_id=? AND action='ARRIVAL'", (d_str, sid)).fetchone()
        act, st = ("ARRIVAL", "EARLY" if now.time() <= LATE_CUTOFF else "LATE") if not arr else ("GOING HOME", "DEPARTED")
        c.execute("INSERT INTO logs (date,student_id,name,student_class,action,scan_time,status,scanner_room) VALUES (?,?,?,?,?,?,?,?)", (d_str,sid,name,scls,act,t_str,st,p.get("room","Gate")))
    return jsonify({"ok":True,"status":st,"msg":f"✅ {name} ({scls})<br>{act} at {t_str} — [{st}]"})

@app.route("/dashboard")
def dashboard():
