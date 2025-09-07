from flask import Flask, render_template, request, redirect, url_for, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone
import os
from werkzeug.utils import secure_filename
import base64

# -------------------- SETUP --------------------
app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///attendance.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join("static", "images", "student_photos")

db = SQLAlchemy(app)

# Dummy RFID → Student mapping
rfid_to_student = {
    "AD FF 15 05": {"name": "Arjun R", "register_no": "24CS0101", "hostel_status": "Hostel"},
    "64 25 63 7B": {"name": "Meera S", "register_no": "24CS0102", "hostel_status": "Day Scholar"},
    "BA 32 2C C1": {"name": "Kiran P", "register_no": "24CS0103", "hostel_status": "Hostel"},
    "6A 14 57 C1": {"name": "Divya K", "register_no": "24CS0104", "hostel_status": "Day Scholar"},
    "7A 11 13 C1": {"name": "Rahul M", "register_no": "24CS0105", "hostel_status": "Hostel"},
    "5C 08 AA 00": {"name": "Sneha V", "register_no": "24CS0106", "hostel_status": "Day Scholar"}
}

# -------------------- MODELS --------------------
class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    register_no = db.Column(db.String(20), nullable=False)
    hostel_status = db.Column(db.String(20), nullable=False)
    rfid_uid = db.Column(db.String(50), unique=True, nullable=False)
    photo = db.Column(db.String(200), default="default.png")  # photo filename

class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    photo = db.Column(db.String(200), default="default.png")  # store photo filename


# Create DB + populate dummy students
with app.app_context():
    db.create_all()
    if Student.query.count() == 0:
        for uid, details in rfid_to_student.items():
            db.session.add(Student(
                name=details['name'],
                register_no=details['register_no'],
                hostel_status=details['hostel_status'],
                rfid_uid=uid
            ))
        db.session.commit()

# -------------------- ROUTES --------------------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/rfid_scan')
def rfid_scan_page():
    return render_template('rfid_scan.html')

# API endpoint (ESP32 will POST RFID tag here)
@app.route('/rfid', methods=['POST'])
def rfid_api():
    data = request.get_json()
    tag = data.get("uid")
    photo_data = data.get("photo")  # base64 image from frontend

    student = Student.query.filter_by(rfid_uid=tag).first()
    if student:
        filename = "default.png"
        if photo_data:
            filename = f"{student.register_no}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}.png"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            with open(filepath, "wb") as f:
                f.write(base64.b64decode(photo_data.split(",")[1]))

        new_attendance = Attendance(student_id=student.id, photo=filename)
        db.session.add(new_attendance)
        db.session.commit()

        return jsonify({
            "status": "success",
            "student": {
                "id": student.id,
                "name": student.name,
                "register_no": student.register_no,
                "hostel_status": student.hostel_status,
                "photo": filename
            }
        }), 200
    else:
        return jsonify({"status": "error", "message": "Unknown RFID card"}), 400


@app.route('/upload_photo', methods=['GET', 'POST'])
def upload_photo():
    if request.method == 'POST':
        file = request.files['photo']
        if file:
            filename = secure_filename(file.filename)
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(save_path)

            student = Student.query.filter_by(photo="default.png").first()
            if student:
                student.photo = filename
                db.session.commit()

            return redirect(url_for('index'))
    return render_template('upload_photo.html')


@app.route('/student/<int:student_id>')
def student_details(student_id):
    student = Student.query.get_or_404(student_id)
    latest_attendance = Attendance.query.filter_by(student_id=student.id).order_by(Attendance.timestamp.desc()).first()
    return render_template('student_details.html', student=student, timestamp=latest_attendance.timestamp)


@app.route('/admin')
def admin_dashboard():
    logs = db.session.query(Attendance, Student).join(Student).order_by(Attendance.timestamp.desc()).all()
    attendance_logs = [
        {
            "student_name": student.name,
            "register_no": student.register_no,
            "hostel_status": student.hostel_status,
            "rfid": student.rfid_uid,
            "timestamp": attendance.timestamp,
            "photo": attendance.photo
        }
        for attendance, student in logs
    ]
    return render_template('admin_dashboard.html', attendance_logs=attendance_logs)



@app.route('/latest_attendance')
def latest_attendance():
    latest = db.session.query(Attendance, Student)\
        .join(Student)\
        .order_by(Attendance.id.desc())\
        .first()
    if latest:
        attendance, student = latest
        ts_utc = attendance.timestamp.replace(tzinfo=timezone.utc).isoformat()
        return jsonify({
            "id": attendance.id,   # 👈 unique identifier
            "name": student.name,
            "register_no": student.register_no,
            "timestamp": ts_utc,
            "photo": getattr(attendance, "photo", None)
        })
    return jsonify({})


# -------------------- MAIN --------------------
if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    app.run(debug=True, host='0.0.0.0')
