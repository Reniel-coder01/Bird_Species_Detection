"""Minimal, safe login blueprint.

This file intentionally uses only pure-Python and Flask-level APIs
so it avoids native/compiled modules that can cause segfaults.

Usage:
    Ensure `/home/pi/Webapp` is on Python path (or run from that folder),
    then in your Flask app:

        from system.loginPage import bp as login_bp
        app.register_blueprint(login_bp, url_prefix='/login')

The blueprint serves a very small login form and performs a simple
credentials check. It does not use sessions, databases, or native libs.
"""

from flask import Blueprint, render_template_string, request

bp = Blueprint('login', __name__)

_TEMPLATE = """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8">
    <title>Login</title>
  </head>
  <body>
    <h2>Login</h2>
    <form method="post">
      <label>Username: <input name="username" required></label><br>
      <label>Password: <input name="password" type="password" required></label><br>
      <button type="submit">Sign in</button>
    </form>
    {% if error %}<p style="color:red">{{ error }}</p>{% endif %}
  </body>
</html>
"""


@bp.route('/', methods=('GET', 'POST'))
def login():
    """Render the login form and perform a trivial credential check.

    This is intentionally minimal: using only Flask templating and
    request parsing avoids touching native code that could segfault.
    """
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')

        # Example credentials (do NOT use in production)
        if username == 'admin' and password == 'raspberry':
            return render_template_string('<p>Login successful</p>')
        error = 'Invalid username or password'

    return render_template_string(_TEMPLATE, error=error)
import os
import sys

# Auto-activate project's virtualenv and ensure working directory is Webapp root.
# This attempts to reproduce `cd Webapp && source venv/bin/activate` by:
#  - changing cwd to Webapp root
#  - setting VIRTUAL_ENV and PATH to point at the venv
#  - re-execing the venv python interpreter so the process runs inside the venv
here = os.path.abspath(os.path.dirname(__file__))
# webapp_root should be the directory that contains this Flask app (the `system` folder).
# Previously this was set to the parent which caused static paths to point outside the
# repository workspace. Use `here` so `static/` resolves to `/home/pi/Webapp/system/static`.
webapp_root = here
venv_dir = os.path.join(webapp_root, 'venv')
venv_python = os.path.join(venv_dir, 'bin', 'python3')

# If we're not already inside a virtualenv and a project venv exists, set env
# and re-exec using the venv python. Otherwise ensure cwd is the webapp root.
if os.environ.get('VIRTUAL_ENV') is None and os.path.exists(venv_python):
    # Set VIRTUAL_ENV and prepend venv bin to PATH like `activate` does
    os.environ['VIRTUAL_ENV'] = venv_dir
    os.environ['PATH'] = os.path.join(venv_dir, 'bin') + os.pathsep + os.environ.get('PATH', '')
    # Ensure we run from the Webapp root
    os.chdir(webapp_root)
    # Re-exec with the venv python interpreter (this replaces current process)
    os.execv(venv_python, [venv_python] + sys.argv)
else:
    # No project venv or already active; just make sure cwd is webapp root
    try:
        os.chdir(webapp_root)
    except Exception:
        # If chdir fails, continue anyway — the app may still run
        pass

from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, abort
from functools import wraps
import json
import time
from flask import Response
import threading
import gc
from datetime import timedelta, datetime
try:
    import openpyxl  # type: ignore
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side  # type: ignore
except Exception:
    openpyxl = None
import shutil
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import random
import string
from dotenv import load_dotenv

# Debug/verbosity control
LOG_DEBUG = os.environ.get('DEBUG', '0') == '1'

# Initialize servo control
try:
    import board
    import busio
    from adafruit_servokit import ServoKit
    
    # Initialize the I2C bus
    print("Initializing I2C bus...")
    i2c = busio.I2C(board.SCL, board.SDA)
    
    # Initialize ServoKit with debug info
    print("Initializing ServoKit...")
    kit = ServoKit(channels=16)
    
    # Test each servo channel
    for channel in range(4):  # We're using channels 0-3
        try:
            kit.servo[channel].angle = 90
            print(f"Initialized servo channel {channel}")
        except Exception as channel_error:
            print(f"Warning: Could not initialize channel {channel}: {channel_error}")
    
    print("ServoKit initialization completed")
except Exception as e:
    print(f"Error initializing ServoKit: {e}")
    kit = None
try:
    import cv2
except Exception:
    cv2 = None
try:
    from system.camera_safe import SafeCamera, CameraError
except Exception:
    # If the new module isn't available for any reason, fall back to cv2.VideoCapture usage
    SafeCamera = None
    CameraError = Exception

# --- YOLO TFLite model (Bird Detection) ---
imgsz = 256  # Changed to multiple of 32
model = None
labels = []
inference_lock = threading.Lock()
# Absolute model and labels paths (use provided correct paths)
MODEL_PATH = '/home/pi/Webapp/best_full_integer_quant_edgetpu.tflite'
LABELS_PATH = '/home/pi/Webapp/Bird_classes.txt'

# Detection runtime control
DETECTION_ACTIVE = False  # global flag: when False, skip model.predict calls
DETECTION_LOCK = threading.Lock()

# Throttle detection to avoid running expensive model.predict every frame.
# Seconds between detection runs per camera (e.g. 0.5 => 2 detections/sec)
DETECTION_INTERVAL = float(os.environ.get('DETECTION_INTERVAL', '0.5'))
# track last detection time per camera key
LAST_DETECTION_TIMES = {}

# When detection confidence >= this threshold, capture and save an image
# Detection threshold: when a detection's confidence >= this, attempt to save
SAVE_CONF_THRESHOLD = 0.65
# Minimum seconds between save attempts for the same label (prevents flooding)
# User requested a 3 second delay/cooldown
SAVE_COOLDOWN = 3
# Helper function to migrate archived files
def migrate_archived_files():
    """Move any archived files from old location (uploads/Archived) to new location (static/Archived)."""
    old_archive = os.path.join(UPLOAD_DIR, 'Archived')
    if not os.path.isdir(old_archive):
        return
    
    try:
        # Move each species folder from old to new location
        for sub in os.listdir(old_archive):
            old_path = os.path.join(old_archive, sub)
            if not os.path.isdir(old_path):
                continue
            
            # Ensure target directory exists
            new_path = os.path.join(ARCHIVE_DIR, sub)
            os.makedirs(new_path, exist_ok=True)
            
            # Move all files
            for f in os.listdir(old_path):
                if not os.path.isfile(os.path.join(old_path, f)):
                    continue
                old_file = os.path.join(old_path, f)
                new_file = os.path.join(new_path, f)
                try:
                    if not os.path.exists(new_file):
                        shutil.move(old_file, new_file)
                except Exception as e:
                    print(f"Error moving {old_file}: {e}")
            
            # Try to remove old species dir if empty
            try:
                os.rmdir(old_path)
            except:
                pass
        
        # Try to remove old archive root if empty
        try:
            os.rmdir(old_archive)
        except:
            pass
    except Exception as e:
        print(f"Error during archive migration: {e}")

# Directory structure for uploads and archives
UPLOAD_DIR = os.path.join(webapp_root, 'static', 'uploads')
ARCHIVE_DIR = os.path.join(webapp_root, 'static', 'Archived')  # separate from uploads
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(ARCHIVE_DIR, exist_ok=True)

# Move any existing archived files from old to new location
migrate_archived_files()

# Track last-save times per label (and optionally camera)
_last_saved = {}

def _save_detection(frame, label, conf):
    """Save detection image and create a species DB entry if not recently saved.

    Returns (saved_bool, filepath_or_msg).
    """
    try:
        key = label
        now = time.time()
        last = _last_saved.get(key, 0)
        if now - last < SAVE_COOLDOWN:
            return False, 'Cooldown'

        # reserve the slot immediately to avoid concurrent saves
        _last_saved[key] = now

        # build filename and per-species folder
        ts = int(now)
        safe_label = ''.join(c for c in label if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')[:50]
        species_dir = os.path.join(UPLOAD_DIR, safe_label)
        try:
            os.makedirs(species_dir, exist_ok=True)
        except Exception as e:
            return False, f'DirError: {e}'

        # filename includes confidence percent
        conf_pct = max(1, min(100, int(conf * 100)))
        fname = f"{safe_label}_{ts}_{conf_pct}.jpg"
        fpath = os.path.join(species_dir, fname)

        # We'll perform the actual write and DB insertion in a background thread
        def _do_save(frame_copy, fpath_local, rel_path_local, conf_val, label_key):
            try:
                # Delay as requested (3 seconds)
                time.sleep(3)
                # Write JPEG with quality proportional to confidence
                q = max(1, min(100, int(conf_val * 100)))
                try:
                    cv2.imwrite(fpath_local, frame_copy, [int(cv2.IMWRITE_JPEG_QUALITY), q])
                except Exception as e:
                    print(f"WriteError: {e}")
                    return

                # insert into species table (best-effort)
                try:
                    conn = sqlite3.connect(USER_DB)
                    c = conn.cursor()
                    c.execute("INSERT INTO species (name, description, image_path, is_archived) VALUES (?, ?, ?, 0)",
                              (safe_label, f"Captured at {time.ctime(time.time())} (conf={conf_val:.2f})", rel_path_local))
                    conn.commit()
                    conn.close()
                except Exception as e:
                    print(f"FileSaved.DBError: {e}")
            finally:
                # keep the last saved timestamp as the time the save was scheduled
                _last_saved[label_key] = time.time()

        # copy the frame (to avoid modifications while background thread runs)
        try:
            frame_copy = frame.copy()
        except Exception:
            frame_copy = frame

        rel_path = os.path.join('uploads', safe_label, fname)
        t = threading.Thread(target=_do_save, args=(frame_copy, fpath, rel_path, conf, key), daemon=True)
        t.start()

        return True, f"Scheduled:{rel_path}"
    except Exception as e:
        return False, str(e)

def load_model_if_needed():
    """Load YOLO model and labels if not already loaded."""
    global model, labels
    with DETECTION_LOCK:
        try:
            if model is not None and labels:
                return True, "Model already loaded"
            
            from ultralytics import YOLO
            print("Loading YOLO model...")
            
            if not os.path.exists(MODEL_PATH):
                return False, f"Model file not found: {MODEL_PATH}"
                
            try:
                model = YOLO(MODEL_PATH, task='detect', verbose=False)
                print("Model loaded successfully")
            except Exception as e:
                return False, f"Failed to load model: {e}"
                
            if not os.path.exists(LABELS_PATH):
                return False, "Labels file not found"
                
            try:
                with open(LABELS_PATH, 'r') as f:
                    labels = [l.strip() for l in f.readlines() if l.strip()]
                print(f"Loaded {len(labels)} labels")
                return True, "Model and labels loaded successfully"
            except Exception as e:
                return False, f"Failed to load labels: {e}"
        except Exception as e:
            return False, f"Failed to load model system: {e}"

def unload_model():
    """Unload the model to free resources (best-effort)."""
    global model, labels
    with DETECTION_LOCK:
        try:
            model = None
            labels = []
            gc.collect()
            return True, "Model unloaded"
        except Exception as e:
            return False, f"Failed to unload model: {e}"

try:
    # Only preload the YOLO model at import time if explicitly requested via
    # PRELOAD_MODEL=1. Otherwise defer loading until detection is started.
    PRELOAD = os.environ.get('PRELOAD_MODEL', '0') == '1'
    if PRELOAD:
        from ultralytics import YOLO
        model_path = MODEL_PATH
        if os.path.exists(model_path):
            try:
                # Load on CPU by default to avoid EdgeTPU native delegate crashes.
                try:
                    model = YOLO(model=model_path, task='detect', verbose=False, device='cpu')
                except TypeError:
                    model = YOLO(model=model_path, task='detect', verbose=False)
                if LOG_DEBUG:
                    print(f"Loaded YOLO model from {model_path}")
            except Exception as _e:
                if LOG_DEBUG:
                    print(f"Warning: failed to load YOLO model: {_e}")
        else:
            if LOG_DEBUG:
                print(f"YOLO model file not found at {model_path}")
        labels_path = LABELS_PATH
        if os.path.exists(labels_path):
            try:
                with open(labels_path, 'r') as f:
                    labels = [l.strip() for l in f.readlines() if l.strip()]
                if LOG_DEBUG:
                    print(f"Loaded {len(labels)} labels from {labels_path}")
            except Exception as _e:
                if LOG_DEBUG:
                    print(f"Warning: failed to read labels: {_e}")
        else:
            if LOG_DEBUG:
                print(f"Labels file not found at {labels_path}")
    else:
        if LOG_DEBUG:
            print("PRELOAD_MODEL not set; deferring YOLO load until detection start")
except Exception as e:
    if LOG_DEBUG:
        print(f"ultralytics YOLO not available: {e}")

# Login required decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in first', 'danger')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Placeholder for camera and GPIO functionality
GPIO = None
import sqlite3, os
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')
app.permanent_session_lifetime = timedelta(minutes=30)
# Configure static file serving
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0  # Disable caching for development

# Load environment variables
load_dotenv()

# Gmail Configuration for direct SMTP
GMAIL_ADDRESS = 'ascotians@gmail.com'
GMAIL_PASSWORD = 'hqguvmcuiwnwgrmd'  # App password (spaces removed)

# OTP and verification storage (in-memory, consider using Redis or database for production)
OTP_STORAGE = {}  # {email: {'otp': code, 'timestamp': time, 'attempts': count}}
OTP_EXPIRY = 300  # OTP expires after 5 minutes
OTP_ATTEMPTS = 3  # Max attempts before lockout

# Simple in-memory failed login tracker to reduce brute-force attempts.
# Keyed by username or IP. This is intentionally simple; for production use
# a persistent store (redis, database) and consider rate-limiting middleware.
FAILED_LOGINS = {}
FAILED_LIMIT = 5
LOCKOUT_SECONDS = 60

def _login_key(username=None, ip=None):
    # prefer username key, fallback to remote IP
    if username:
        return f"user:{username}"
    if ip:
        return f"ip:{ip}"
    return "unknown"

def record_failed_attempt(key):
    now = time.time()
    info = FAILED_LOGINS.get(key, {'count': 0, 'first': now, 'lock_until': 0})
    info['count'] = info.get('count', 0) + 1
    # if exceeding limit, set lockout
    if info['count'] >= FAILED_LIMIT:
        info['lock_until'] = now + LOCKOUT_SECONDS
    FAILED_LOGINS[key] = info

def clear_failed_attempts(key):
    try:
        if key in FAILED_LOGINS:
            FAILED_LOGINS.pop(key, None)
    except Exception:
        pass

def is_locked(key):
    info = FAILED_LOGINS.get(key)
    if not info:
        return False
    lock_until = info.get('lock_until', 0)
    if lock_until and time.time() < lock_until:
        return True
    # lock expired -> reset
    if lock_until and time.time() >= lock_until:
        FAILED_LOGINS.pop(key, None)
        return False
    return False

# --- OTP and Email Verification Functions ---
def generate_otp(length=6):
    """Generate a random OTP of specified length."""
    return ''.join(random.choices(string.digits, k=length))

def send_otp_email(email, otp):
    """Send OTP verification email using direct SMTP."""
    try:
        # Print to console for reference
        print(f"\n{'='*60}")
        print(f"EMAIL VERIFICATION CODE FOR: {email}")
        print(f"OTP CODE: {otp}")
        print(f"{'='*60}\n")
        
        # Send via direct SMTP
        try:
            # Create message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = 'Your Bird Detection App - Email Verification Code'
            msg['From'] = GMAIL_ADDRESS
            msg['To'] = email
            
            # HTML body
            html = f"""
            <html>
                <body style="font-family: Arial, sans-serif; color: #333;">
                    <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                        <h2 style="color: #0066ff;">Email Verification</h2>
                        <p>Your verification code is:</p>
                        <div style="background-color: #f0f0f0; padding: 20px; text-align: center; border-radius: 8px; margin: 20px 0;">
                            <h1 style="color: #0066ff; letter-spacing: 5px; margin: 0;">{otp}</h1>
                        </div>
                        <p style="color: #666; font-size: 14px;">This code expires in 5 minutes.</p>
                    </div>
                </body>
            </html>
            """
            
            part = MIMEText(html, 'html')
            msg.attach(part)
            
            # Connect to Gmail SMTP server and send
            with smtplib.SMTP('smtp.gmail.com', 587) as server:
                server.starttls()  # Start TLS encryption
                server.login(GMAIL_ADDRESS, GMAIL_PASSWORD)
                server.send_message(msg)
            
            print(f"✓ Email sent successfully to {email}")
            return True, "Verification code sent to email"
            
        except smtplib.SMTPAuthenticationError:
            print(f"✗ Email authentication failed. Check credentials.")
            print(f"  Note: If Gmail 2FA is enabled, use App Password instead of regular password")
            return True, "Verification code created (check console)"
        except Exception as mail_error:
            print(f"✗ Email sending failed: {mail_error}")
            return True, "Verification code created (check console)"
    
    except Exception as e:
        print(f"Error in send_otp_email: {e}")
        return False, f"Failed to create verification code: {str(e)}"

def create_otp(email):
    """Create and store OTP for email."""
    otp = generate_otp()
    now = time.time()
    OTP_STORAGE[email] = {
        'otp': otp,
        'timestamp': now,
        'attempts': 0
    }
    return otp

def verify_otp(email, entered_otp):
    """Verify the OTP entered by user."""
    if email not in OTP_STORAGE:
        return False, "No OTP found for this email"
    
    otp_data = OTP_STORAGE[email]
    now = time.time()
    
    # Check if OTP has expired
    if now - otp_data['timestamp'] > OTP_EXPIRY:
        OTP_STORAGE.pop(email, None)
        return False, "OTP has expired. Please request a new one."
    
    # Check attempts
    if otp_data['attempts'] >= OTP_ATTEMPTS:
        OTP_STORAGE.pop(email, None)
        return False, "Too many failed attempts. Please request a new OTP."
    
    # Verify OTP
    if otp_data['otp'] == entered_otp:
        OTP_STORAGE.pop(email, None)
        return True, "OTP verified successfully"
    
    # Increment attempts
    otp_data['attempts'] += 1
    remaining = OTP_ATTEMPTS - otp_data['attempts']
    return False, f"Invalid OTP. {remaining} attempts remaining."

def clear_otp(email):
    """Clear OTP for email."""
    OTP_STORAGE.pop(email, None)

# GPS functionality disabled
gps_connected = False
print("GPS functionality is disabled - location data will not be available")

# Camera control routes without WebSocket
@app.route('/camera-status')
@login_required
def camera_status():
    location = "[GPS not available]"
    return jsonify({
        'camera1': {'status': 'ready', 'message': 'Camera 1 ready', 'location': location, 'index': 0},
        'camera2': {'status': 'ready', 'message': 'Camera 2 ready', 'location': location, 'index': 2}
    })

# Camera runtime state and capture management
CAMERA_INDEX = {
    'camera1': 0,  # user requested mapping: camera1 -> index 0
    'camera2': 2   # camera2 -> index 2
}

# Whether each camera is enabled (used by the toggle endpoint and template)
CAMERA_ENABLED = {
    'camera1': False,
    'camera2': False
}

# Capture objects cache
_cap_lock = threading.Lock()
_cap_objects = {}

def get_capture(camera_key):
    """Return an open cv2.VideoCapture for camera_key, creating it if needed."""
    if cv2 is None:
        return None
    idx = CAMERA_INDEX.get(camera_key)
    if idx is None:
        return None
    with _cap_lock:
        cap = _cap_objects.get(camera_key)
        # If we have a SafeCamera implementation prefer it
        if SafeCamera is not None:
            if cap is None or not getattr(cap, 'isOpened', lambda: False)():
                cam = SafeCamera(index=idx, width=640, height=480, open_timeout=3.0)
                try:
                    cam.open()
                    _cap_objects[camera_key] = cam
                except CameraError:
                    # leave cam as None so caller may handle absence
                    cam = None
                return cam
            return cap
        else:
            # fallback: regular VideoCapture
            if cap is None or not cap.isOpened():
                cap = cv2.VideoCapture(idx)
                try:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                except Exception:
                    pass
                _cap_objects[camera_key] = cap
            return cap

def release_all_captures():
    with _cap_lock:
        for k, cap in list(_cap_objects.items()):
            try:
                cap.release()
            except Exception:
                pass
            _cap_objects.pop(k, None)

def gen_frames(camera_key):
    """Generator that yields MJPEG frames for Flask streaming."""
    while True:
        cap = get_capture(camera_key)
        if cap is None:
            time.sleep(0.5)
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + b'' + b'\r\n')
            continue
            
        ret, frame = cap.read()
        if not ret:
            try:
                with _cap_lock:
                    if camera_key in _cap_objects:
                        _cap_objects[camera_key].release()
                        _cap_objects.pop(camera_key, None)
            except Exception:
                pass
            time.sleep(0.1)
            continue
        # Run detection (only if detection is active) and draw boxes on the frame
        if DETECTION_ACTIVE and cv2 is not None:
            try:
                # Ensure model is loaded lazily if not already present
                if model is None:
                    ok, msg = load_model_if_needed()
                    if not ok and LOG_DEBUG:
                        print(f"Model load failed before detection: {msg}")

                # Throttle detection per camera to reduce CPU usage
                now = time.time()
                last = LAST_DETECTION_TIMES.get(camera_key, 0)
                if model is not None and (now - last) >= DETECTION_INTERVAL:
                    LAST_DETECTION_TIMES[camera_key] = now
                    # prepare input (keep 3 channels)
                    input_frame = frame[:, :, :3]
                    with inference_lock:
                        outs = model.predict(
                            source=input_frame,
                            conf=0.5,
                            imgsz=imgsz,
                            verbose=False,
                            stream=False,
                            show=False,
                        )
                    for out in outs:
                        for box in out.boxes:
                            try:
                                obj_cls = int(box.cls.numpy()[0])
                                conf = float(box.conf.numpy()[0])
                                bb = box.xyxy.numpy()[0]
                                x1, y1, x2, y2 = map(int, bb)
                                label = labels[obj_cls] if obj_cls < len(labels) else str(obj_cls)
                                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                                cv2.putText(frame, f"{label} {conf:.2f}", (x1, max(y1 - 10, 0)),
                                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
                                # If confidence is high enough, attempt to save the detection
                                try:
                                    if conf >= SAVE_CONF_THRESHOLD:
                                        saved, info = _save_detection(frame, label, conf)
                                        if saved:
                                            # small visual indicator on the frame
                                            cv2.putText(frame, f"Saved: {label}", (x1, min(y2 + 20, frame.shape[0]-10)),
                                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 128, 255), 2)
                                except Exception:
                                    pass
                            except Exception:
                                # skip malformed box
                                continue
                else:
                    # Skip running the model this frame (throttled)
                    if LOG_DEBUG:
                        # Print minimal debug info only when requested
                        print(f"Skipping detection for {camera_key}; interval not elapsed")
            except Exception as e:
                # Don't break the stream on detection errors; log and continue
                if LOG_DEBUG:
                    print(f"Detection error: {e}")

        # Show detection status overlay
        try:
            status_text = 'Detection: ON' if DETECTION_ACTIVE else 'Detection: OFF'
            cv2.putText(frame, status_text, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 0), 2)
        except Exception:
            pass

        # encode frame as JPEG
        try:
            ret2, buffer = cv2.imencode('.jpg', frame)
            if not ret2:
                continue
            frame_bytes = buffer.tobytes()
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        except Exception:
            continue


@app.route('/video_feed/<camera_id>')
@login_required
def video_feed(camera_id):
    # camera_id should be 'camera1' or 'camera2'
    if camera_id not in CAMERA_INDEX:
        return "Not Found", 404
    # mark enabled (so UI and status align)
    CAMERA_ENABLED[camera_id] = True
    return Response(gen_frames(camera_id), mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route('/toggle-camera', methods=['POST'])
@login_required
def toggle_camera():
    data = request.get_json() or {}
    camera = data.get('camera')
    enabled = data.get('enabled')
    if camera not in CAMERA_INDEX:
        return jsonify({'success': False, 'error': 'Unknown camera'})
    # Normalize
    enabled = bool(enabled)
    CAMERA_ENABLED[camera] = enabled

    # If disabling, attempt a safe release with short retries to allow driver buffer cleanup.
    if not enabled:
        # Hold cap lock while we inspect and mutate _cap_objects
        with _cap_lock:
            cap = _cap_objects.get(camera)
            if cap is not None:
                # Best-effort: try SafeCamera API first, then fallback to VideoCapture.release()
                try:
                    # If SafeCamera exposes a close or stop method, prefer that
                    if hasattr(cap, 'close'):
                        try:
                            cap.close()
                        except Exception:
                            pass
                    elif hasattr(cap, 'stop'):
                        try:
                            cap.stop()
                        except Exception:
                            pass
                    else:
                        try:
                            cap.release()
                        except Exception:
                            pass
                finally:
                    # Remove from cache immediately so new opens don't race with old handle
                    _cap_objects.pop(camera, None)

        # Give the driver a short moment to free buffers before returning (helps avoid EBUSY)
        try:
            time.sleep(0.2)
        except Exception:
            pass

    return jsonify({'success': True, 'camera': camera, 'enabled': CAMERA_ENABLED[camera]})

@app.route('/servo-control', methods=['POST'])
@login_required
def servo_control():
    """Handle servo control requests."""
    global kit
    
    if kit is None:
        try:
            from adafruit_servokit import ServoKit
            kit = ServoKit(channels=16)
            print("ServoKit initialized in servo_control")
        except Exception as e:
            print(f"Failed to initialize ServoKit: {e}")
            return jsonify({'success': False, 'error': 'Servo controller not available'})
    
    try:
        data = request.json
        if not data or 'servo' not in data or 'value' not in data:
            return jsonify({'success': False, 'error': 'Invalid request'})
        
        servo_name = data['servo']
        angle = float(data['value'])
        
        # Map servo names to channels
        servo_map = {
            'cam1-pan': 0,
            'cam1-tilt': 1,
            'cam2-pan': 2,
            'cam2-tilt': 3
        }
        
        if servo_name not in servo_map:
            return jsonify({'success': False, 'error': f'Invalid servo name: {servo_name}'})
            
        # Ensure angle is within valid range
        angle = max(0, min(180, angle))
        
        # Set servo angle
        channel = servo_map[servo_name]
        kit.servo[channel].angle = angle
        print(f"Setting {servo_name} (channel {channel}) to {angle} degrees")
        
        return jsonify({'success': True, 'message': f'Set {servo_name} to {angle} degrees'})
    except Exception as e:
        error_msg = f"Servo control error: {str(e)}"
        print(error_msg)
        return jsonify({'success': False, 'error': error_msg})

@app.route('/start-detection')
@login_required
def start_detection():
    global DETECTION_ACTIVE
    # Try to ensure model is loaded before enabling detection
    ok, msg = True, 'Model already present'
    if model is None:
        ok, msg = load_model_if_needed()
    if not ok:
        return jsonify({'success': False, 'message': f'Could not start detection: {msg}'})

    DETECTION_ACTIVE = True
    return jsonify({'success': True, 'message': 'Detection started', 'detail': msg})

@app.route('/stop-detection')
@login_required
def stop_detection():
    global DETECTION_ACTIVE
    DETECTION_ACTIVE = False
    # Try to unload model to free EdgeTPU resources if desired
    ok, msg = unload_model()
    return jsonify({'success': True, 'message': 'Detection stopped', 'unloaded': ok, 'detail': msg})

# --- Database path ---
USER_DB = 'users.db'

# --- Initialize users.db ---
def migrate_archived_files():
    """Move any archived files from old location (uploads/Archived) to new location (static/Archived)."""
    old_archive = os.path.join(UPLOAD_DIR, 'Archived')
    if not os.path.isdir(old_archive):
        return
    
    try:
        # Move each species folder from old to new location
        for sub in os.listdir(old_archive):
            old_path = os.path.join(old_archive, sub)
            if not os.path.isdir(old_path):
                continue
            
            # Ensure target directory exists
            new_path = os.path.join(ARCHIVE_DIR, sub)
            os.makedirs(new_path, exist_ok=True)
            
            # Move all files
            for f in os.listdir(old_path):
                if not os.path.isfile(os.path.join(old_path, f)):
                    continue
                old_file = os.path.join(old_path, f)
                new_file = os.path.join(new_path, f)
                try:
                    if not os.path.exists(new_file):
                        shutil.move(old_file, new_file)
                except Exception as e:
                    print(f"Error moving {old_file}: {e}")
            
            # Try to remove old species dir if empty
            try:
                os.rmdir(old_path)
            except:
                pass
        
        # Try to remove old archive root if empty
        try:
            os.rmdir(old_archive)
        except:
            pass
    except Exception as e:
        print(f"Error during archive migration: {e}")

def init_user_db():
    new_db = not os.path.exists(USER_DB)
    conn = sqlite3.connect(USER_DB)
    c = conn.cursor()
    if new_db:
        # Create users table
        c.execute('''CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT NOT NULL UNIQUE,
                        email TEXT UNIQUE,
                        password TEXT NOT NULL,
                        is_verified INTEGER DEFAULT 0)''')
        # Create default admin account - pre-verified with provided Gmail
        hashed_pw = generate_password_hash('ascotians1234')
        c.execute(
            "INSERT INTO users (username, email, password, is_verified) VALUES (?, ?, ?, 1)",
            ('admin', 'ascotians@gmail.com', hashed_pw)
        )
        
        # Create species table with is_archived flag
        c.execute('''CREATE TABLE species (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT,
                        image_path TEXT,
                        is_archived INTEGER DEFAULT 0)''')
        conn.commit()
    else:
        # Check if species table exists, if not create it
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='species'")
        if not c.fetchone():
            c.execute('''CREATE TABLE species (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT,
                        image_path TEXT,
                        is_archived INTEGER DEFAULT 0)''')
            conn.commit()
        else:
            # Check if is_archived column exists
            c.execute("PRAGMA table_info(species)")
            columns = [col[1] for col in c.fetchall()]
            if 'is_archived' not in columns:
                c.execute("ALTER TABLE species ADD COLUMN is_archived INTEGER DEFAULT 0")
                conn.commit()
        
        # Migrate users table: add email and is_verified columns if they don't exist
        c.execute("PRAGMA table_info(users)")
        user_columns = [col[1] for col in c.fetchall()]
        if 'email' not in user_columns:
            # SQLite doesn't allow adding UNIQUE to existing table, so just add without constraint
            # UNIQUE will be enforced at application level
            c.execute("ALTER TABLE users ADD COLUMN email TEXT")
            conn.commit()
        if 'is_verified' not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER DEFAULT 1")
            conn.commit()
    conn.close()

init_user_db()

# --- Login ---
@app.route('/', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
        
    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '')

        # basic validation
        if not username or not password:
            flash('Username and password are required', 'danger')
            return render_template('login.html')

        key = _login_key(username=username, ip=request.remote_addr)
        if is_locked(key):
            flash('Too many failed attempts. Try again later.', 'danger')
            return render_template('login.html')

        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        c.execute("SELECT id, password, is_verified FROM users WHERE username=?", (username,))
        user_row = c.fetchone()
        conn.close()

        if user_row and check_password_hash(user_row[1], password):
            # Check if email is verified (is_verified is the 3rd column)
            is_verified = user_row[2] if len(user_row) > 2 else 0
            
            if is_verified == 1:
                # Email verified - allow login
                clear_failed_attempts(key)
                session.clear()
                session.permanent = True
                session['user_id'] = user_row[0]
                session['username'] = username
                flash('Login successful!', 'success')
                return redirect(url_for('dashboard'))
            else:
                # Email not verified
                flash('Please verify your email before logging in. Check your inbox for the verification code.', 'danger')
        else:
            # record failed attempt and give generic message
            record_failed_attempt(key)
            flash('Invalid username or password', 'danger')
    return render_template('login.html')

# --- Signup with Email Verification ---
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        # Basic validation
        if not username or not email or not password or not confirm_password:
            flash('All fields are required', 'danger')
            return render_template('signup.html')
        
        if len(password) < 6:
            flash('Password must be at least 6 characters long', 'danger')
            return render_template('signup.html')
        
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return render_template('signup.html')
        
        # Validate email format
        if '@' not in email or '.' not in email:
            flash('Please enter a valid email address', 'danger')
            return render_template('signup.html')

        # Check if username already exists
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        c.execute("SELECT id FROM users WHERE username = ?", (username,))
        if c.fetchone():
            conn.close()
            flash('Username already exists. Try another.', 'danger')
            return render_template('signup.html')
        
        c.execute("SELECT id FROM users WHERE email = ?", (email,))
        if c.fetchone():
            conn.close()
            flash('Email already registered. Try logging in or use another email.', 'danger')
            return render_template('signup.html')
        
        conn.close()

        # Generate OTP and send verification email
        otp = create_otp(email)
        success, msg = send_otp_email(email, otp)
        
        if not success:
            clear_otp(email)
            flash(f'Could not send verification email: {msg}', 'danger')
            return render_template('signup.html')

        # Store signup data temporarily in session for verification
        session['pending_signup'] = {
            'username': username,
            'email': email,
            'password': generate_password_hash(password)
        }
        session['verification_email'] = email
        
        flash('Verification code sent to your email! Please check your inbox.', 'success')
        return redirect(url_for('verify_email'))
    
    return render_template('signup.html')

# --- Email Verification Route ---
@app.route('/verify-email', methods=['GET', 'POST'])
def verify_email():
    if 'verification_email' not in session:
        flash('Please sign up first', 'danger')
        return redirect(url_for('signup'))
    
    email = session.get('verification_email')
    
    if request.method == 'POST':
        otp_entered = request.form.get('otp', '').strip()
        
        if not otp_entered:
            flash('Please enter the verification code', 'danger')
            return render_template('verify_email.html', email=email)
        
        # Verify OTP
        verified, msg = verify_otp(email, otp_entered)
        
        if not verified:
            flash(msg, 'danger')
            return render_template('verify_email.html', email=email)
        
        # OTP verified - create user account
        pending = session.get('pending_signup')
        if not pending:
            flash('Session expired. Please sign up again.', 'danger')
            session.clear()
            return redirect(url_for('signup'))
        
        try:
            conn = sqlite3.connect(USER_DB)
            c = conn.cursor()
            c.execute(
                "INSERT INTO users (username, email, password, is_verified) VALUES (?, ?, ?, 1)",
                (pending['username'], email, pending['password'])
            )
            conn.commit()
            conn.close()
            
            # Clear session
            session.clear()
            
            flash('Email verified! Your account has been created. Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError as e:
            flash(f'Error creating account: {str(e)}', 'danger')
            return render_template('verify_email.html', email=email)
        except Exception as e:
            print(f"Error creating user account: {e}")
            flash('An error occurred while creating your account', 'danger')
            return render_template('verify_email.html', email=email)
    
    return render_template('verify_email.html', email=email)

# --- Resend OTP Route ---
@app.route('/resend-otp', methods=['POST'])
def resend_otp():
    if 'verification_email' not in session:
        return jsonify({'success': False, 'message': 'Session expired'}), 400
    
    email = session.get('verification_email')
    
    # Clear old OTP and create new one
    clear_otp(email)
    otp = create_otp(email)
    success, msg = send_otp_email(email, otp)
    
    if success:
        return jsonify({'success': True, 'message': 'New verification code sent to your email'})
    else:
        return jsonify({'success': False, 'message': msg}), 500

# --- Dashboard and Navigation Routes ---
@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/detection')
@login_required
def detection():
    return render_template('SidebarMenu/Detection.html')

@app.route('/reports')
@login_required
def reports():
    return render_template('SidebarMenu/Report.html')

@app.route('/monthly-stats')
@login_required
def monthly_stats():
    return render_template('SidebarMenu/Stats.html')

@app.route('/api/stats', methods=['POST'])
@login_required
def get_stats():
    """
    Get monthly statistics for bird detections.
    Expected JSON: {"year": 2025, "month": 11}
    """
    try:
        data = request.get_json()
        year = data.get('year')
        month = data.get('month')
        
        if not year or not month or month < 1 or month > 12:
            return jsonify({'error': 'Invalid year or month'}), 400
        
        # Get all species directories
        upload_base = os.path.join(webapp_root, 'static', 'uploads')
        
        # Scientific name mapping
        scientific_map = {
            'Agapornis_personatus': 'Agapornis personata',
            'Agapornis personatus': 'Agapornis personata',
            'Blue_Masked_Lovebird': 'Agapornis personata',
            'Blue Masked Lovebird': 'Agapornis personata',
            'Chestnut_Munia': 'Lonchura atricapilla',
            'Chestnut Munia': 'Lonchura atricapilla',
            'Collared_Kingfisher': 'Todiramphus chloris',
            'Collared Kingfisher': 'Todiramphus chloris',
            'Crested_Myna': 'Acridotheres cristatellus',
            'Crested Myna': 'Acridotheres cristatellus',
            'Crow': 'Corvus spp.',
            'Curlew': 'Numenius arquata',
            'Dove': 'Columba livia',
            'Eurasian_Tree_Sparrow': 'Passer montanus',
            'Eurasian Tree Sparrow': 'Passer montanus',
            'Garden_Sunbird': 'Cinnyris jugularis',
            'Garden Sunbird': 'Cinnyris jugularis',
            'Great_Egret': 'Ardea alba',
            'Great Egret': 'Ardea alba',
            'Guinea_Fowl': 'Numida meleagris',
            'Guinea Fowl': 'Numida meleagris',
            'Male_Daurian_Redstart': 'Phoenicurus auroreus',
            'Male Daurian Redstart': 'Phoenicurus auroreus',
            'Mallard': 'Anas platyrhynchos',
            'Muscovy_Duck': 'Cairina moschata',
            'Muscovy Duck': 'Cairina moschata',
            'Myna': 'Acridotheres tristis',
            'Native_Chicken': 'Gallus gallus domesticus',
            'Native Chicken': 'Gallus gallus domesticus',
            'Peacock': 'Pavo cristatus',
            'Philippine_Eagle': 'Pithecophaga jefferyi',
            'Philippine Eagle': 'Pithecophaga jefferyi',
            'Philippine_Coucal': 'Centropus viridis',
            'Philippine Coucal': 'Centropus viridis',
            'Philippine_Pied_Fantail': 'Rhipidura nigritorquis',
            'Philippine Pied Fantail': 'Rhipidura nigritorquis',
            'Quail': 'Coturnix coturnix',
            'Scarlet_Macaw_Parrot': 'Ara macao',
            'Scarlet Macaw Parrot': 'Ara macao',
            'Sparrow': 'Passer domesticus'
        }
        
        total_detections = 0
        unique_species = set()
        hourly_counts = {}  # Track detections by hour
        species_counts = {}  # total per species for the month
        
        # Iterate through all species folders
        if os.path.exists(upload_base):
            for species_folder in os.listdir(upload_base):
                species_path = os.path.join(upload_base, species_folder)
                
                if not os.path.isdir(species_path):
                    continue
                
                # Check files in this species folder
                for filename in os.listdir(species_path):
                    if not filename.lower().endswith(('.jpg', '.jpeg', '.png')):
                        continue
                    
                    try:
                        # Parse filename format: species_timestamp_confidence.ext
                        base = os.path.splitext(filename)[0]
                        parts = base.split('_')
                        
                        if len(parts) >= 3:
                            timestamp = int(parts[-2])
                            # Convert to datetime
                            dt = datetime.fromtimestamp(timestamp)
                            
                            # Check if file is from the selected month/year
                            if dt.year == year and dt.month == month:
                                total_detections += 1
                                unique_species.add(species_folder)
                                species_counts[species_folder] = species_counts.get(species_folder, 0) + 1
                                # Track hourly activity
                                hour_key = dt.strftime('%H:00')
                                hourly_counts[hour_key] = hourly_counts.get(hour_key, 0) + 1
                    except (ValueError, IndexError) as e:
                        if LOG_DEBUG:
                            print(f"Error parsing filename {filename}: {e}")
                        continue
        
        # Find peak activity time
        peak_time = 'N/A'
        if hourly_counts:
            peak_hour = max(hourly_counts, key=hourly_counts.get)
            peak_time = f"{peak_hour} ({hourly_counts[peak_hour]} detections)"

        # Build species list with counts and scientific names
        species_list = []
        for sp, cnt in species_counts.items():
            sci = scientific_map.get(sp) or scientific_map.get(sp.replace('_', ' ')) or ''
            species_list.append({'name': sp, 'scientificName': sci, 'count': cnt})

        # Top species by detections (top 5)
        top_species = sorted(species_list, key=lambda x: x['count'], reverse=True)[:5]

        return jsonify({
            'totalDetections': total_detections,
            'uniqueSpecies': len(unique_species),
            'peakActivityTime': peak_time,
            'speciesList': species_list,
            'topSpecies': top_species,
            'hourlyData': hourly_counts
        }), 200
        
    except Exception as e:
        print(f"Error in get_stats: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/reports', methods=['POST'])
@login_required
def api_reports():
    """
    Generate detection reports.
    Request JSON: { filter: 'today'|'week'|'month'|'custom', start: 'YYYY-MM-DD', end: 'YYYY-MM-DD' }
    Response: { rows: [ {date, species, count, time}, ... ] }
    """
    try:
        data = request.get_json(force=True) or {}
        filt = data.get('filter', 'today')
        start = data.get('start')
        end = data.get('end')

        # determine date range
        today = datetime.now().date()
        if filt == 'today':
            start_date = today
            end_date = today
        elif filt == 'week':
            start_date = today - timedelta(days=today.weekday())  # monday
            end_date = today
        elif filt == 'month':
            start_date = today.replace(day=1)
            end_date = today
        elif filt == 'custom' and start and end:
            start_date = datetime.strptime(start, '%Y-%m-%d').date()
            end_date = datetime.strptime(end, '%Y-%m-%d').date()
        else:
            # default to today
            start_date = today
            end_date = today

        upload_base = os.path.join(webapp_root, 'static', 'uploads')

        # Scientific name mapping (simple, curated list)
        # User-provided exact mappings (include keys with underscores and spaces)
        scientific_map = {
            'Agapornis_personatus': 'Agapornis personata',
            'Agapornis personatus': 'Agapornis personata',
            'Blue_Masked_Lovebird': 'Agapornis personata',
            'Blue Masked Lovebird': 'Agapornis personata',
            'Chestnut_Munia': 'Lonchura atricapilla',
            'Chestnut Munia': 'Lonchura atricapilla',
            'Collared_Kingfisher': 'Todiramphus chloris',
            'Collared Kingfisher': 'Todiramphus chloris',
            'Crested_Myna': 'Acridotheres cristatellus',
            'Crested Myna': 'Acridotheres cristatellus',
            'Crow': 'Corvus spp.',
            'Curlew': 'Numenius arquata',
            'Dove': 'Columba livia',
            'Eurasian_Tree_Sparrow': 'Passer montanus',
            'Eurasian Tree Sparrow': 'Passer montanus',
            'Garden_Sunbird': 'Cinnyris jugularis',
            'Garden Sunbird': 'Cinnyris jugularis',
            'Great_Egret': 'Ardea alba',
            'Great Egret': 'Ardea alba',
            'Guinea_Fowl': 'Numida meleagris',
            'Guinea Fowl': 'Numida meleagris',
            'Male_Daurian_Redstart': 'Phoenicurus auroreus',
            'Male Daurian Redstart': 'Phoenicurus auroreus',
            'Mallard': 'Anas platyrhynchos',
            'Muscovy_Duck': 'Cairina moschata',
            'Muscovy Duck': 'Cairina moschata',
            'Myna': 'Acridotheres tristis',
            'Native_Chicken': 'Gallus gallus domesticus',
            'Native Chicken': 'Gallus gallus domesticus',
            'Peacock': 'Pavo cristatus',
            'Philippine_Eagle': 'Pithecophaga jefferyi',
            'Philippine Eagle': 'Pithecophaga jefferyi',
            'Philippine_Coucal': 'Centropus viridis',
            'Philippine Coucal': 'Centropus viridis',
            'Philippine_Pied_Fantail': 'Rhipidura nigritorquis',
            'Philippine Pied Fantail': 'Rhipidura nigritorquis',
            'Quail': 'Coturnix coturnix',
            'Scarlet_Macaw_Parrot': 'Ara macao',
            'Scarlet Macaw Parrot': 'Ara macao',
            'Sparrow': 'Passer domesticus'
        }

        # Aggregate counts by date and species
        counts = {}  # {(date_str, species): count}
        times = {}   # {(date_str, species): list of times}

        if os.path.exists(upload_base):
            for species_folder in os.listdir(upload_base):
                species_path = os.path.join(upload_base, species_folder)
                if not os.path.isdir(species_path):
                    continue
                for filename in os.listdir(species_path):
                    if not filename.lower().endswith(('.jpg', '.jpeg', '.png')):
                        continue
                    try:
                        base = os.path.splitext(filename)[0]
                        parts = base.split('_')
                        if len(parts) >= 3:
                            ts = int(parts[-2])
                            dt = datetime.fromtimestamp(ts)
                            ddate = dt.date()
                            if ddate < start_date or ddate > end_date:
                                continue
                            date_str = ddate.strftime('%Y-%m-%d')
                            key = (date_str, species_folder)
                            counts[key] = counts.get(key, 0) + 1
                            times.setdefault(key, []).append(dt.strftime('%H:%M'))
                    except Exception:
                        continue

        # Helper to compute season from month (Northern hemisphere simple mapping)
        def month_to_season(m):
            m = int(m)
            if m in (12, 1, 2):
                return 'Winter'
            if m in (3, 4, 5):
                return 'Spring'
            if m in (6, 7, 8):
                return 'Summer'
            return 'Autumn'

        # Build rows sorted by date desc then species
        rows = []
        # Also accumulate overall species totals and hourly counts for summary
        species_totals = {}
        hourly_counts = {}

        for (date_str, species), cnt in counts.items():
            tlist = times.get((date_str, species), [])
            # pick most frequent hour/min or first
            time_val = tlist[0] if tlist else ''
            # attach scientific name if available
            sci = scientific_map.get(species) or scientific_map.get(species.replace('_', ' ')) or ''
            # derive season from the date string
            try:
                mon = int(date_str.split('-')[1])
                season = month_to_season(mon)
            except Exception:
                season = ''

            rows.append({
                'date': date_str,
                'species': species,
                'scientificName': sci,
                'count': cnt,
                'time': time_val,
                'season': season
            })

            # accumulate totals
            species_totals[species] = species_totals.get(species, 0) + cnt
            # accumulate hourly counts based on time entries
            for tstr in tlist:
                try:
                    hour = tstr.split(':')[0]
                    hour_key = f"{hour}:00"
                    hourly_counts[hour_key] = hourly_counts.get(hour_key, 0) + 1
                except Exception:
                    pass

        rows.sort(key=lambda r: (r['date'], r['species']), reverse=True)

        # summary
        total_detections = sum(species_totals.values())
        unique_species_count = len(species_totals)
        peak_time = 'N/A'
        if hourly_counts:
            peak_hour = max(hourly_counts, key=hourly_counts.get)
            peak_time = f"{peak_hour} ({hourly_counts[peak_hour]} detections)"

        species_list = []
        for sp, cnt in species_totals.items():
            sci = scientific_map.get(sp) or scientific_map.get(sp.replace('_', ' ')) or ''
            species_list.append({'name': sp, 'scientificName': sci, 'count': cnt})

        top_species = sorted(species_list, key=lambda x: x['count'], reverse=True)[:5]

        return jsonify({
            'rows': rows,
            'summary': {
                'totalDetections': total_detections,
                'uniqueSpecies': unique_species_count,
                'peakActivityTime': peak_time,
                'topSpecies': top_species
            }
        }), 200
    except Exception as e:
        print(f"Error in api_reports: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/reports/xlsx', methods=['POST'])
@login_required
def api_reports_xlsx():
    """Generate a styled Excel (.xlsx) report and return as attachment."""
    if openpyxl is None:
        return jsonify({'error': 'openpyxl not installed on server'}), 500

    try:
        data = request.get_json(force=True) or {}
        # Reuse api_reports logic by performing same aggregation here
        filt = data.get('filter', 'today')
        start = data.get('start')
        end = data.get('end')

        today = datetime.now().date()
        if filt == 'today':
            start_date = today
            end_date = today
        elif filt == 'week':
            start_date = today - timedelta(days=today.weekday())
            end_date = today
        elif filt == 'month':
            start_date = today.replace(day=1)
            end_date = today
        elif filt == 'custom' and start and end:
            start_date = datetime.strptime(start, '%Y-%m-%d').date()
            end_date = datetime.strptime(end, '%Y-%m-%d').date()
        else:
            start_date = today
            end_date = today

        upload_base = os.path.join(webapp_root, 'static', 'uploads')

        # Recreate scientific_map (same as in api_reports)
        scientific_map = {
            'Agapornis_personatus': 'Agapornis personata',
            'Agapornis personatus': 'Agapornis personata',
            'Blue_Masked_Lovebird': 'Agapornis personata',
            'Blue Masked Lovebird': 'Agapornis personata',
            'Chestnut_Munia': 'Lonchura atricapilla',
            'Chestnut Munia': 'Lonchura atricapilla',
            'Collared_Kingfisher': 'Todiramphus chloris',
            'Collared Kingfisher': 'Todiramphus chloris',
            'Crested_Myna': 'Acridotheres cristatellus',
            'Crested Myna': 'Acridotheres cristatellus',
            'Crow': 'Corvus spp.',
            'Curlew': 'Numenius arquata',
            'Dove': 'Columba livia',
            'Eurasian_Tree_Sparrow': 'Passer montanus',
            'Eurasian Tree Sparrow': 'Passer montanus',
            'Garden_Sunbird': 'Cinnyris jugularis',
            'Garden Sunbird': 'Cinnyris jugularis',
            'Great_Egret': 'Ardea alba',
            'Great Egret': 'Ardea alba',
            'Guinea_Fowl': 'Numida meleagris',
            'Guinea Fowl': 'Numida meleagris',
            'Male_Daurian_Redstart': 'Phoenicurus auroreus',
            'Male Daurian Redstart': 'Phoenicurus auroreus',
            'Mallard': 'Anas platyrhynchos',
            'Muscovy_Duck': 'Cairina moschata',
            'Muscovy Duck': 'Cairina moschata',
            'Myna': 'Acridotheres tristis',
            'Native_Chicken': 'Gallus gallus domesticus',
            'Native Chicken': 'Gallus gallus domesticus',
            'Peacock': 'Pavo cristatus',
            'Philippine_Eagle': 'Pithecophaga jefferyi',
            'Philippine Eagle': 'Pithecophaga jefferyi',
            'Philippine_Coucal': 'Centropus viridis',
            'Philippine Coucal': 'Centropus viridis',
            'Philippine_Pied_Fantail': 'Rhipidura nigritorquis',
            'Philippine Pied Fantail': 'Rhipidura nigritorquis',
            'Quail': 'Coturnix coturnix',
            'Scarlet_Macaw_Parrot': 'Ara macao',
            'Scarlet Macaw Parrot': 'Ara macao',
            'Sparrow': 'Passer domesticus'
        }

        # Aggregate rows
        counts = {}
        times = {}
        if os.path.exists(upload_base):
            for species_folder in os.listdir(upload_base):
                species_path = os.path.join(upload_base, species_folder)
                if not os.path.isdir(species_path):
                    continue
                for filename in os.listdir(species_path):
                    if not filename.lower().endswith(('.jpg', '.jpeg', '.png')):
                        continue
                    try:
                        base = os.path.splitext(filename)[0]
                        parts = base.split('_')
                        if len(parts) >= 3:
                            ts = int(parts[-2])
                            dt = datetime.fromtimestamp(ts)
                            ddate = dt.date()
                            if ddate < start_date or ddate > end_date:
                                continue
                            date_str = ddate.strftime('%Y-%m-%d')
                            key = (date_str, species_folder)
                            counts[key] = counts.get(key, 0) + 1
                            times.setdefault(key, []).append(dt.strftime('%H:%M'))
                    except Exception:
                        continue

        rows = []
        species_totals = {}
        for (date_str, species), cnt in counts.items():
            tlist = times.get((date_str, species), [])
            time_val = tlist[0] if tlist else ''
            sci = scientific_map.get(species) or scientific_map.get(species.replace('_', ' ')) or ''
            rows.append({'date': date_str, 'species': species, 'scientificName': sci, 'count': cnt, 'time': time_val})
            species_totals[species] = species_totals.get(species, 0) + cnt

        total_detections = sum(species_totals.values())

        # Build Excel
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Detections'

        # Styles
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4F81BD', end_color='4F81BD', fill_type='solid')
        center_align = Alignment(horizontal='center', vertical='center')
        left_align = Alignment(horizontal='left', vertical='center')
        thin = Side(border_style='thin', color='DDDDDD')
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        # Title row
        ws.merge_cells('A1:E1')
        ws['A1'] = f"Detection Report ({start_date} to {end_date})"
        ws['A1'].font = Font(bold=True, size=14)
        ws['A1'].alignment = left_align

        # Header
        headers = ['Date', 'Common Name', 'Scientific Name', 'Count', 'Time (AM/PM)']
        for i, h in enumerate(headers, start=1):
            cell = ws.cell(row=3, column=i, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align
            cell.border = border

        # Rows
        row_idx = 4
        for r in rows:
            ws.cell(row=row_idx, column=1, value=r['date']).alignment = left_align
            ws.cell(row=row_idx, column=2, value=r['species']).alignment = left_align
            ws.cell(row=row_idx, column=3, value=r['scientificName']).alignment = left_align
            ws.cell(row=row_idx, column=4, value=r['count']).alignment = center_align
            # convert to AM/PM
            try:
                hh, mm = (r.get('time') or '').split(':')
                hh = int(hh)
                ampm = 'PM' if hh >= 12 else 'AM'
                hh = hh % 12
                if hh == 0: hh = 12
                timestr = f"{hh}:{mm} {ampm}"
            except Exception:
                timestr = r.get('time') or ''
            ws.cell(row=row_idx, column=5, value=timestr).alignment = center_align
            row_idx += 1

        # Footer total
        ws.cell(row=row_idx + 1, column=3, value='Total Detections').font = Font(bold=True)
        ws.cell(row=row_idx + 1, column=4, value=total_detections).font = Font(bold=True)

        # Column widths
        ws.column_dimensions['A'].width = 14
        ws.column_dimensions['B'].width = 28
        ws.column_dimensions['C'].width = 32
        ws.column_dimensions['D'].width = 10
        ws.column_dimensions['E'].width = 16

        # Apply border to all data cells for neatness
        for r in ws.iter_rows(min_row=3, max_row=row_idx, min_col=1, max_col=5):
            for cell in r:
                cell.border = border

        # Save to bytes
        from io import BytesIO
        bio = BytesIO()
        wb.save(bio)
        bio.seek(0)

        return Response(bio.read(), mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={
            'Content-Disposition': f'attachment; filename="detection_report_{start_date}_{end_date}.xlsx"'
        })
    except Exception as e:
        print(f"Error in api_reports_xlsx: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/system-info')
@login_required
def system_info():
    # System info page removed. Previously returned 'SidebarMenu/SystemInfo.html'.
    # Keep API endpoint `/api/system-info` if required; return 404 for the page.
    return abort(404)

@app.route('/gallery_view')
@login_required
def gallery_view():
    species = request.args.get('species')
    if not species:
        return redirect(url_for('species_folder'))
    return render_template('gallery_view.html', species=species)

@app.route('/api/system-info')
@login_required
def api_system_info():
    """API endpoint to get system information (CPU, RAM, Network, Storage)."""
    try:
        import psutil
        import shutil
        
        # CPU information
        cpu_percent = psutil.cpu_percent(interval=1)
        cpu_freq = psutil.cpu_freq()
        
        # Get CPU temperature (Raspberry Pi specific)
        cpu_temp = "N/A"
        try:
            with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
                temp_raw = int(f.read().strip())
                cpu_temp = f"{temp_raw / 1000:.1f} °C"
        except:
            pass
        
        # RAM information
        ram = psutil.virtual_memory()
        
        # Network information
        net_io = psutil.net_io_counters()
        
        # Storage information
        disk_main = shutil.disk_usage('/')
        disk_boot = shutil.disk_usage('/boot/firmware') if os.path.exists('/boot/firmware') else shutil.disk_usage('/boot')
        
        def bytes_to_human(b):
            """Convert bytes to human readable format."""
            for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
                if b < 1024.0:
                    return f"{b:.2f} {unit}"
                b /= 1024.0
            return f"{b:.2f} PB"
        
        return jsonify({
            'cpu': {
                'percent': cpu_percent,
                'frequency': f"{cpu_freq.current:.0f} MHz",
                'min_frequency': f"{cpu_freq.min:.0f} MHz",
                'max_frequency': f"{cpu_freq.max:.0f} MHz",
                'temperature': cpu_temp
            },
            'ram': {
                'percent': ram.percent,
                'total': bytes_to_human(ram.total),
                'used': bytes_to_human(ram.used),
                'free': bytes_to_human(ram.free),
                'available': bytes_to_human(ram.available)
            },
            'network': {
                'download': {
                    'speed': '0',
                    'speed_unit': '0 kB/s',
                    'speed_numeric': 0,
                    'rx_bytes': bytes_to_human(net_io.bytes_recv),
                    'rx_packets': f"{net_io.packets_recv:,}",
                    'errors': net_io.errin
                },
                'upload': {
                    'speed': '0',
                    'speed_unit': '0 kB/s',
                    'speed_numeric': 0,
                    'tx_bytes': bytes_to_human(net_io.bytes_sent),
                    'tx_packets': f"{net_io.packets_sent:,}",
                    'errors': net_io.errout
                }
            },
            'storage': {
                'main': {
                    'percent': (disk_main.used / disk_main.total) * 100,
                    'total': bytes_to_human(disk_main.total),
                    'used': bytes_to_human(disk_main.used),
                    'free': bytes_to_human(disk_main.free)
                },
                'boot': {
                    'percent': (disk_boot.used / disk_boot.total) * 100,
                    'total': bytes_to_human(disk_boot.total),
                    'used': bytes_to_human(disk_boot.used),
                    'free': bytes_to_human(disk_boot.free)
                }
            }
        })
    except Exception as e:
        print(f"Error getting system info: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/species-folder')
@login_required
def api_species_folder():
    """API endpoint to get species list with available detection dates."""
    species_list = []
    all_dates = set()
    
    try:
        # Read all subfolders from the uploads directory
        if os.path.isdir(UPLOAD_DIR):
            for sub in sorted(os.listdir(UPLOAD_DIR)):
                subpath = os.path.join(UPLOAD_DIR, sub)
                # Only include directories
                if not os.path.isdir(subpath):
                    continue
                
                # Get all image files and extract dates
                dates = set()
                files = sorted(os.listdir(subpath))
                for f in files:
                    if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                        try:
                            # Try to extract timestamp from filename
                            base = os.path.splitext(f)[0]
                            parts = base.split('_')
                            if len(parts) >= 3:
                                ts = int(parts[-2])
                                date_str = time.strftime('%Y-%m-%d', time.localtime(ts))
                            else:
                                # Fall back to file modification time
                                ts = os.path.getmtime(os.path.join(subpath, f))
                                date_str = time.strftime('%Y-%m-%d', time.localtime(ts))
                            
                            dates.add(date_str)
                            all_dates.add(date_str)
                        except Exception as e:
                            print(f"Error extracting date from {f}: {e}")
                
                species_list.append({
                    'name': sub,
                    'dates': sorted(list(dates))
                })
    except Exception as e:
        print(f"Error reading uploads directory: {e}")
    
    return jsonify({
        'species': species_list,
        'all_dates': sorted(list(all_dates))
    })


@app.route('/species-folder')
@login_required
def species_folder():
    """
    Display all subfolders from the uploads directory.
    This always reads from the filesystem to show actual species folders,
    with optional database metadata (name, description, image_path).
    """
    species_list = []
    
    try:
        # Read all subfolders from the uploads directory
        if os.path.isdir(UPLOAD_DIR):
            for sub in sorted(os.listdir(UPLOAD_DIR)):
                subpath = os.path.join(UPLOAD_DIR, sub)
                # Only include directories
                if not os.path.isdir(subpath):
                    continue
                
                # Try to get metadata from database first
                db_entry = None
                try:
                    conn = sqlite3.connect(USER_DB)
                    c = conn.cursor()
                    c.execute("SELECT id, name, description, image_path FROM species WHERE name = ?", (sub,))
                    db_entry = c.fetchone()
                    conn.close()
                except Exception as e:
                    print(f"Error querying database for {sub}: {e}")
                
                # If we have database metadata, use it
                if db_entry:
                    sid = db_entry[0]
                    name = db_entry[1] if len(db_entry) > 1 else sub
                    desc = db_entry[2] if len(db_entry) > 2 else ''
                    img_path = db_entry[3] if len(db_entry) > 3 else None
                    
                    # Extract latest date from files in the folder
                    latest_date = None
                    latest_timestamp = 0
                    try:
                        files = os.listdir(subpath)
                        for f in files:
                            if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                                # Extract timestamp from filename
                                try:
                                    parts = f.rsplit('_', 2)
                                    if len(parts) >= 2 and parts[-2].isdigit():
                                        timestamp = int(parts[-2])
                                        if timestamp > latest_timestamp:
                                            latest_timestamp = timestamp
                                except (ValueError, IndexError):
                                    pass
                        
                        if latest_timestamp > 0:
                            latest_date = datetime.fromtimestamp(latest_timestamp).strftime('%Y-%m-%d')
                    except:
                        pass
                    
                    species_list.append({
                        'id': sid,
                        'name': name,
                        'description': desc,
                        'image_path': img_path,
                        'latest_date': latest_date
                    })
                else:
                    # Build from filesystem: find first image in the folder
                    files = sorted(os.listdir(subpath))
                    img_file = None
                    latest_date = None
                    latest_timestamp = 0
                    
                    for f in files:
                        if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                            if not img_file:
                                img_file = f
                            
                            # Extract timestamp from filename (format: Species_Timestamp_Confidence.jpg)
                            try:
                                parts = f.rsplit('_', 2)  # Split from right to get species_timestamp_confidence
                                if len(parts) >= 2 and parts[-2].isdigit():
                                    timestamp = int(parts[-2])
                                    if timestamp > latest_timestamp:
                                        latest_timestamp = timestamp
                            except (ValueError, IndexError):
                                pass
                    
                    img_path = None
                    if img_file:
                        img_path = os.path.join('uploads', sub, img_file)
                    
                    # Convert latest timestamp to date string (YYYY-MM-DD)
                    if latest_timestamp > 0:
                        latest_date = datetime.fromtimestamp(latest_timestamp).strftime('%Y-%m-%d')
                    
                    # Format the name nicely (replace underscores with spaces)
                    display_name = sub.replace('_', ' ')
                    species_list.append({
                        'id': None,
                        'name': sub,  # Keep original for linking
                        'display_name': display_name,  # Nice formatted name
                        'description': f'Folder: {sub}',
                        'image_path': img_path,
                        'latest_date': latest_date
                    })
    except Exception as e:
        print(f"Error reading uploads directory: {e}")
    
    return render_template('SidebarMenu/Folder.html', species_list=species_list)

@app.route('/api/species-images/<species_name>')
@login_required
def get_species_images(species_name):
    """Get all images for a specific species folder."""
    try:
        # Clean species name to match folder structure
        safe_name = ''.join(c for c in species_name if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')
        species_dir = os.path.join(UPLOAD_DIR, safe_name)
        
        if not os.path.exists(species_dir):
            if LOG_DEBUG:
                print(f"Species dir not found: {species_dir}")
            return jsonify({'error': f'Species folder not found: {safe_name}'}), 404
            
        images = []
        for f in sorted(os.listdir(species_dir)):
            if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                # Extract timestamp and confidence from filename if present
                # Format: species_timestamp_confidence.jpg
                try:
                    base = os.path.splitext(f)[0]
                    parts = base.split('_')
                    if len(parts) >= 3:
                        ts = int(parts[-2])
                        conf = int(parts[-1]) / 100.0
                        time_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))
                    else:
                        ts = os.path.getmtime(os.path.join(species_dir, f))
                        conf = None
                        time_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))
                except Exception as e:
                    print(f"Failed to parse timestamp for {f}: {e}")
                    ts = os.path.getmtime(os.path.join(species_dir, f))
                    conf = None
                    time_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))
                
                # Construct the correct relative path for the image
                rel_path = f'uploads/{safe_name}/{f}'
                # Create both types of URLs to help debug
                file_url = url_for('static', filename=rel_path)
                abs_file_path = os.path.join(webapp_root, 'static', rel_path)
                if LOG_DEBUG:
                    print(f"Adding image: {file_url} (exists={os.path.exists(abs_file_path)})")

                if os.path.exists(abs_file_path):
                    images.append({
                        'url': file_url,
                        'timestamp': time_str,
                        'ts': int(ts),
                        'confidence': conf,
                        'filename': f,
                        'filesize': os.path.getsize(abs_file_path)
                    })
        
        return jsonify({
            'species': species_name,
            'images': sorted(images, key=lambda x: x['url'])
        })
    except Exception as e:
        print(f"Error getting species images: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/delete-image', methods=['POST'])
@login_required
def api_delete_image():
    """Delete one or more image files for a species.

    Expected JSON: { "species": "Species_Name", "filenames": ["img1.jpg","img2.jpg"] }
    Returns: { success: True, deleted: [..], errors: {filename: message} }
    """
    try:
        data = request.get_json(force=True)
        if not data:
            return jsonify({'success': False, 'error': 'Missing JSON body'}), 400

        species = data.get('species')
        filenames = data.get('filenames')
        if not species or not filenames:
            return jsonify({'success': False, 'error': 'Missing species or filenames'}), 400

        # sanitize species name to folder style used by get_species_images
        safe_name = ''.join(c for c in species if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')
        species_dir = os.path.join(UPLOAD_DIR, safe_name)

        if not os.path.isdir(species_dir):
            return jsonify({'success': False, 'error': f"Species folder not found: {safe_name}"}), 404

        deleted = []
        errors = {}
        for fname in filenames:
            # prevent directory traversal
            if '..' in fname or fname.startswith('/') or fname.startswith('\\'):
                errors[fname] = 'Invalid filename'
                continue
            file_path = os.path.join(species_dir, fname)
            # normalize and ensure within species_dir
            file_path = os.path.normpath(file_path)
            if not file_path.startswith(os.path.normpath(species_dir)):
                errors[fname] = 'Invalid path'
                continue
            if os.path.exists(file_path) and os.path.isfile(file_path):
                try:
                    # move directly to archive directory without species subfolder
                    os.makedirs(ARCHIVE_DIR, exist_ok=True)
                    # Add species name as prefix to avoid filename conflicts
                    archive_filename = f"{safe_name}_{os.path.basename(fname)}"
                    dest_path = os.path.join(ARCHIVE_DIR, archive_filename)

                    print(f"Moving {file_path} -> {dest_path}")  # debug: show exact paths

                    try:
                        shutil.move(file_path, dest_path)
                        deleted.append(fname)
                    except Exception as move_err:
                        print(f"Move failed, trying copy+remove: {move_err}")
                        # fallback to rename (copy) then remove
                        shutil.copy2(file_path, dest_path)
                        os.remove(file_path)
                        deleted.append(fname)
                except Exception as e:
                    print(f"Archive error for {fname}: {e}")
                    errors[fname] = str(e)
            else:
                errors[fname] = 'File not found'

        return jsonify({'success': True, 'deleted': deleted, 'errors': errors})
    except Exception as e:
        print(f"Error in api_delete_image: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/archive')
@login_required
def archive():
    try:
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        
        # First check if the species table exists
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='species'")
        if not c.fetchone():
            # Create the table if it doesn't exist
            c.execute('''CREATE TABLE species (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT,
                        image_path TEXT,
                        is_archived INTEGER DEFAULT 0)''')
            conn.commit()
            return render_template('SidebarMenu/Archive.html', archived_species=[], archived_images=[])
        
        # Check and add missing columns if needed
        c.execute("PRAGMA table_info(species)")
        columns = {col[1] for col in c.fetchall()}
        if 'image_path' not in columns:
            c.execute("ALTER TABLE species ADD COLUMN image_path TEXT")
            conn.commit()
        if 'is_archived' not in columns:
            c.execute("ALTER TABLE species ADD COLUMN is_archived INTEGER DEFAULT 0")
            conn.commit()

        # Use a safe query that works with any schema
        c.execute("SELECT id, name, description FROM species WHERE is_archived = 1")
        rows = c.fetchall()
        conn.close()
        # Create archived_species list without relying on image_path
        archived_species = [{'id': r[0], 'name': r[1], 'description': r[2], 'image_path': ''} for r in rows]
        # Get filesystem-archived images from the canonical archive location
        archived_images = []
        try:
            if os.path.isdir(ARCHIVE_DIR):
                # Iterate over entries in ARCHIVE_DIR. Files directly in ARCHIVE_DIR
                # are supported (flat archive). Directories are scanned as before.
                for entry in sorted(os.listdir(ARCHIVE_DIR)):
                    entry_path = os.path.join(ARCHIVE_DIR, entry)
                    # only consider files directly in the ARCHIVE_DIR (flat archive)
                    if not os.path.isfile(entry_path):
                        continue
                    if not entry.lower().endswith(('.jpg', '.jpeg', '.png')):
                        continue
                    f = entry
                    rel_path = os.path.join('Archived', f)
                    abs_path = os.path.join(webapp_root, 'static', rel_path)
                    if not os.path.exists(abs_path):
                        continue
                    # try to extract species prefix from filename: SpeciesName_rest.jpg
                    # Extract everything before the confidence score (last _XX format or last underscore and numbers)
                    name_without_ext = os.path.splitext(f)[0]
                    parts = name_without_ext.split('_')
                    
                    # Initialize timestamp and confidence
                    timestamp_str = None
                    confidence = None
                    species_name = None
                    
                    # Filename format: SpeciesName_SpeciesName_TIMESTAMP_CONFIDENCE.jpg
                    # Find timestamp (Unix timestamp - long number, 10 digits)
                    # Find confidence (0.XX format - decimal number)
                    
                    if len(parts) >= 3:
                        # Try to find timestamp and confidence from the parts
                        for i in range(len(parts) - 1, -1, -1):
                            part = parts[i]
                            
                            # Check if it's a confidence score
                            if not confidence:
                                # Format 1: 0.XX (like 0.73)
                                if part.startswith('0.') and part[2:].replace('.', '').isdigit():
                                    try:
                                        confidence = float(part)
                                    except:
                                        pass
                                # Format 2: XX or XXX (like 73 or 100 meaning percentage)
                                elif part.isdigit() and len(part) <= 3 and len(part) >= 2:
                                    try:
                                        conf_value = int(part)
                                        if 0 <= conf_value <= 100:  # Valid percentage
                                            confidence = conf_value / 100.0
                                    except:
                                        pass
                            
                            # Check if it's a timestamp (10-digit Unix timestamp)
                            elif not timestamp_str and part.isdigit() and len(part) >= 10 and len(part) <= 11:
                                try:
                                    timestamp_int = int(part)
                                    if 1000000000 < timestamp_int < 9999999999:  # Valid Unix timestamp range
                                        from datetime import datetime
                                        dt = datetime.fromtimestamp(timestamp_int)
                                        # Format like: "Nov 8, 2025 — 8:56 PM"
                                        month = dt.strftime('%b')
                                        day = str(dt.day)  # No leading zero
                                        year = dt.year
                                        hour = dt.strftime('%I').lstrip('0') or '12'  # Remove leading zero
                                        minute = dt.strftime('%M')
                                        ampm = dt.strftime('%p')
                                        timestamp_str = f"{month} {day}, {year} — {hour}:{minute} {ampm}"
                                except:
                                    pass
                        
                        # Species name is everything before the timestamp/confidence
                        # Find where the numeric parts start
                        species_parts = []
                        for part in parts:
                            # Stop when we hit a part that looks like timestamp or confidence
                            if part.isdigit() or part.startswith('0.'):
                                break
                            species_parts.append(part)
                        
                        if species_parts:
                            species_name = '_'.join(species_parts)
                    
                    if not species_name:
                        species_name = name_without_ext
                    
                    archived_images.append({
                        'species': species_name,
                        'filename': f,
                        'image_path': rel_path,
                        'timestamp': timestamp_str,
                        'confidence': confidence
                    })
        except Exception as e:
            print(f"Archive scan error: {e}", flush=True)
            archived_images = []

        # Add any filesystem-only species (derived from filenames) to archived_species
        try:
            existing_names = {s['name'] for s in archived_species}
        except Exception:
            existing_names = set()
        fs_species = {}
        for img in archived_images:
            name = img.get('species') or ''
            if not name:
                continue
            if name not in existing_names and name not in fs_species:
                # pick this image as thumbnail for the species
                fs_species[name] = img.get('image_path')

        for name, thumb in fs_species.items():
            archived_species.append({'id': None, 'name': name, 'description': '', 'image_path': thumb})

        return render_template('SidebarMenu/Archive.html', archived_species=archived_species, archived_images=archived_images)
    except Exception as e:
        print(f"Error in archive route: {str(e)}")
        flash('Error loading archived species', 'error')
        return render_template('SidebarMenu/Archive.html', archived_species=[])

@app.route('/restore-species/<int:species_id>', methods=['POST'])
@login_required
def restore_species(species_id):
    try:
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        # Verify the species exists and is archived
        c.execute("SELECT id FROM species WHERE id = ? AND is_archived = 1", (species_id,))
        if not c.fetchone():
            return jsonify({'success': False, 'error': 'Species not found or not archived'})
        
        c.execute("UPDATE species SET is_archived = 0 WHERE id = ?", (species_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error in restore_species: {str(e)}")
        return jsonify({'success': False, 'error': str(e)})
    finally:
        try:
            conn.close()
        except:
            pass


@app.route('/api/restore-image', methods=['POST'])
@login_required
def api_restore_image():
    """Restore an archived image from uploads/Archived/<species>/<filename> back to uploads/<species>/<filename>."""
    try:
        data = request.get_json(force=True)
        species = data.get('species')
        filename = data.get('filename')
        if not species or not filename:
            return jsonify({'success': False, 'error': 'Missing species or filename'}), 400

        safe_name = (species or '')
        safe_name = ''.join(c for c in safe_name if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')

        # Possible archive locations (flat archive):
        # 1) /Archived/<filename>
        # 2) /Archived/<safe_name>_<filename>  (prefixed filename)
        # 3) legacy: /Archived/<safe_name>/<filename>
        candidate_paths = []
        candidate_paths.append(os.path.join(ARCHIVE_DIR, filename))
        if safe_name:
            candidate_paths.append(os.path.join(ARCHIVE_DIR, f"{safe_name}_{filename}"))
            candidate_paths.append(os.path.join(ARCHIVE_DIR, safe_name, filename))

        found = None
        for p in candidate_paths:
            if os.path.exists(p) and os.path.isfile(p):
                found = p
                break

        if not found:
            # Try to detect species from prefixed filename if species wasn't provided
            if not safe_name and '_' in filename:
                candidate = filename.split('_', 1)[1] if '_' in filename else filename
                p = os.path.join(ARCHIVE_DIR, filename)
                if os.path.exists(p) and os.path.isfile(p):
                    found = p
            if not found:
                return jsonify({'success': False, 'error': 'Archived file not found'}), 404

        # Determine destination species name. If safe_name empty, try to infer from filename prefix
        if not safe_name and '_' in os.path.basename(found):
            inferred = os.path.basename(found).split('_', 1)[0]
            safe_name = ''.join(c for c in inferred if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')
        if not safe_name:
            return jsonify({'success': False, 'error': 'Missing species to restore to'}), 400

        dest_dir = os.path.join(UPLOAD_DIR, safe_name)
        dest_path = os.path.join(dest_dir, filename if not os.path.basename(found).startswith(safe_name + '_') else os.path.basename(found).split('_',1)[1])

        os.makedirs(dest_dir, exist_ok=True)
        shutil.move(found, dest_path)
        return jsonify({'success': True, 'restored': os.path.basename(dest_path)})
    except Exception as e:
        print(f"Error restoring archived image: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/delete-archived-image', methods=['POST'])
@login_required
def api_delete_archived_image():
    try:
        data = request.get_json(force=True)
        species = data.get('species')
        filename = data.get('filename')
        if not species or not filename:
            return jsonify({'success': False, 'error': 'Missing species or filename'}), 400
        safe_name = (species or '')
        safe_name = ''.join(c for c in safe_name if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')

        # Check flat archive first, then prefixed filename, then legacy species subfolder
        candidates = [os.path.join(ARCHIVE_DIR, filename)]
        if safe_name:
            candidates.append(os.path.join(ARCHIVE_DIR, f"{safe_name}_{filename}"))
            candidates.append(os.path.join(ARCHIVE_DIR, safe_name, filename))

        found = None
        for p in candidates:
            if os.path.exists(p) and os.path.isfile(p):
                found = p
                break

        if not found:
            return jsonify({'success': False, 'error': 'File not found'}), 404

        try:
            os.remove(found)
            return jsonify({'success': True, 'deleted': os.path.basename(found)})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/delete-species-permanent/<int:species_id>', methods=['DELETE'])
@login_required
def delete_species_permanent(species_id):
    conn = None
    try:
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        
        # Verify the species exists
        c.execute("SELECT image_path FROM species WHERE id = ?", (species_id,))
        result = c.fetchone()
        if not result:
            return jsonify({'success': False, 'error': 'Species not found'})
            
        # Handle image deletion if it exists
        if result[0]:
            image_path = os.path.join('static', result[0])
            if os.path.exists(image_path):
                try:
                    os.remove(image_path)
                except Exception as e:
                    print(f"Error deleting image file: {str(e)}")
        
        # Delete the database record
        c.execute("DELETE FROM species WHERE id = ?", (species_id,))
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error in delete_species_permanent: {str(e)}")
        return jsonify({'success': False, 'error': str(e)})
    finally:
        try:
            if conn:
                conn.close()
        except:
            pass


def clear_preview_species():
    """Delete species DB rows that are preview/captured samples (description starts with 'Captured at') and remove files.

    Returns dict with counts: {'deleted_rows': n, 'deleted_files': m}
    """
    deleted_rows = 0
    deleted_files = 0
    conn = None
    try:
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        # Check schema for image_path column
        c.execute("PRAGMA table_info(species)")
        cols = [col[1] for col in c.fetchall()]
        if 'image_path' in cols:
            c.execute("SELECT id, image_path FROM species WHERE description LIKE 'Captured at %'")
            rows = c.fetchall()
        else:
            # older schema: only id and description available
            c.execute("SELECT id, NULL as image_path FROM species WHERE description LIKE 'Captured at %'")
            rows = c.fetchall()
        for r in rows:
            sid = r[0]
            img = r[1]
            # attempt to delete file safely
            if img:
                # build absolute path and ensure it's under our uploads dir
                img_abs = os.path.normpath(os.path.join(webapp_root, 'static', img))
                if img_abs.startswith(os.path.normpath(UPLOAD_DIR)) and os.path.exists(img_abs):
                    try:
                        os.remove(img_abs)
                        deleted_files += 1
                    except Exception as _e:
                        print(f"Failed to delete file {img_abs}: {_e}")
            # delete DB row
            try:
                c.execute("DELETE FROM species WHERE id = ?", (sid,))
                deleted_rows += 1
            except Exception as _e:
                print(f"Failed to delete DB row {sid}: {_e}")
        conn.commit()
    except Exception as e:
        print(f"Error clearing preview species: {e}")
    finally:
        try:
            if conn:
                conn.close()
        except:
            pass
    return {'deleted_rows': deleted_rows, 'deleted_files': deleted_files}


@app.route('/cleanup-previews', methods=['POST'])
@login_required
def cleanup_previews_route():
    """HTTP endpoint to remove captured/preview species entries and their files.

    Call with POST (no body required). Returns JSON with counts.
    """
    try:
        result = clear_preview_species()
        return jsonify({'success': True, 'result': result})
    except Exception as e:
        print(f"Error in cleanup_previews_route: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/get-user-info')
def get_user_info():
    """Return current user information."""
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Not logged in'}), 401
        # Get user from the SQLite users.db
        conn = sqlite3.connect(USER_DB)
        c = conn.cursor()
        try:
            c.execute('SELECT id, username, email, is_verified FROM users WHERE id = ?', (session['user_id'],))
            row = c.fetchone()
        finally:
            try:
                conn.close()
            except:
                pass

        if not row:
            return jsonify({'error': 'User not found'}), 404

        user_id, username, email, is_verified = row
        # Map to a simple role system: admin user gets Admin role
        role = 'Admin' if username == 'admin' else 'User'

        return jsonify({
            'email': email,
            'username': username,
            'role': role
        })
    except Exception as e:
        print(f"Error getting user info: {e}")
        return jsonify({'error': 'Failed to get user info'}), 500

@app.route('/logout')
def logout():
    session.clear()  # Remove all session data
    flash('You have been logged out', 'success')
    return redirect(url_for('login'))


if __name__ == '__main__':
    import socket
    import os
    import subprocess
    
    # Kill any existing processes using port 5000 (Windows specific)
    try:
        output = subprocess.check_output("netstat -ano | findstr :5000", shell=True).decode()
        for line in output.split('\n'):
            if 'LISTENING' in line:
                pid = line.strip().split()[-1]
                os.system(f'taskkill /PID {pid} /F')
    except:
        pass
    
    # Get network interfaces
    hostname = socket.gethostname()
    
    # Get all network addresses
    addresses = []
    try:
        output = subprocess.check_output("ipconfig", shell=True).decode()
        for line in output.split('\n'):
            if 'IPv4 Address' in line:
                ip = line.split(':')[1].strip()
                addresses.append(ip)
    except:
        pass
    
    print("\nNetwork Interfaces:")
    print("="*50)
    for addr in addresses:
        print(f"IP Address: {addr}")
    print("="*50)
    
    print("\nStarting Flask server...")
    print("="*50)
    print(f"Hostname: {hostname}")
    print("="*50)
    print("Access URLs:")
    print("Local: http://127.0.0.1:8080")
    print("Network URLs:")
    for addr in addresses:
        print(f"http://{addr}:8080")
    print("="*50)
    print("Press CTRL+C to quit")
    print("="*50)
    
    # Make Flask accessible from other devices on the network
    try:
        # Force Flask to listen on all interfaces
        os.environ['FLASK_RUN_HOST'] = '0.0.0.0'
        app.run(
            host='0.0.0.0',  # Listen on all interfaces
            port=8080,
            debug=True,
            use_reloader=False,
            threaded=True
        )
    except Exception as e:
        print(f"\nError starting server: {e}")
        print("\nTroubleshooting steps:")
        print("1. Check if port 5000 is already in use:")
        os.system('netstat -ano | findstr :5000')
        print("\n2. Check Windows Firewall:")
        print("   - Open Windows Defender Firewall")
        print("   - Click 'Allow an app through firewall'")
        print("   - Make sure Python is allowed on both Private and Public networks")
        print("\n3. Try running as Administrator:")
        print("   - Right-click PowerShell")
        print("   - Select 'Run as Administrator'")
        print("   - Navigate to your project folder")
        print("   - Run: python loginPage.py")
