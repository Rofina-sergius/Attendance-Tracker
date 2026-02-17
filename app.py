import os
import cv2
import time
import sqlite3
import bcrypt
import threading
from threading import Thread
import schedule 
from werkzeug.utils import secure_filename
from face_capture import capture_faces
from face_recognition_module import generate_and_store_face_embeddings
from schedule_manager import schedule_jobs, refresh_schedules
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify

# Flask application setup
app = Flask(__name__)
app.secret_key = 'your_secret_key'

UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Database initialization
def init_db():
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE,
                        password TEXT,
                        role TEXT)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS students (
            regno TEXT PRIMARY KEY,
            name TEXT,
            course TEXT,
            gender TEXT,
            dob TEXT,
            password TEXT,
            image_paths TEXT  -- Store image paths for multiple angles
        )''')

    # Create attendance table
    cursor.execute('''CREATE TABLE IF NOT EXISTS attendance (
                        student_id TEXT,
                        date TEXT,
                        time TEXT,
                        status TEXT,
                        class TEXT,
                        subject TEXT,
                        FOREIGN KEY (student_id) REFERENCES students (regno)
                    )''')
     # Create classes table
    cursor.execute('''CREATE TABLE IF NOT EXISTS classes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE)''')

    # Create subjects table with a foreign key reference to classes
    cursor.execute('''CREATE TABLE IF NOT EXISTS subjects (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE,
                        class_id INTEGER,
                        FOREIGN KEY (class_id) REFERENCES classes (id))''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS embeddings (
                        student_id TEXT UNIQUE,
                        embedding BLOB,
                        FOREIGN KEY (student_id) REFERENCES students (regno)
                    )''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS schedules (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        schedule_name TEXT,
                        time TEXT NOT NULL,
                        repetition TEXT,
                        action TEXT,
                        class_id INTEGER,
                        subject_id INTEGER,
                        created_at TEXT DEFAULT (datetime('now')),
                        FOREIGN KEY (class_id) REFERENCES classes (id),
                        FOREIGN KEY (subject_id) REFERENCES subjects (id)
                    )''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS teacher_subject_mapping (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        teacher_id INTEGER,
                        class_id INTEGER,
                        subject_id INTEGER,
                        FOREIGN KEY (teacher_id) REFERENCES users(id),
                        FOREIGN KEY (class_id) REFERENCES classes(id),
                        FOREIGN KEY (subject_id) REFERENCES subjects(id)
                        )''')
    
    cursor.execute("SELECT * FROM users WHERE username='admin'")
    if cursor.fetchone() is None:
        default_password = 'admin123'
        hashed_password = bcrypt.hashpw(default_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", 
                       ('admin', hashed_password, 'admin'))
        conn.commit()

    conn.close()

# Helper functions
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['POST', 'GET'])
def login():
    if request.method == 'POST':
        regno_or_username = request.form.get('regno') or request.form.get('username') # Can be regno or username based on role
        password = request.form['password']
        role = request.form['role']

        conn = sqlite3.connect('attendance.db')
        cursor = conn.cursor()

        if role == 'student':
            # Query the students table based on regno (registration number)
            cursor.execute("SELECT * FROM students WHERE regno=?", (regno_or_username,))
            student = cursor.fetchone()
            conn.close()

            # Check if student exists and verify password
            if student and bcrypt.checkpw(password.encode('utf-8'), student[5].encode('utf-8')):  # Assuming the password is in the 6th column
                session['username'] = student[1]  # Using the student's name
                session['regno'] = regno_or_username  # Store the regno in session for student-specific actions
                session['role'] = role  # Set role as student

                return redirect(url_for('student_dashboard'))  # Redirect to the student's dashboard
            else:
                flash('Invalid student credentials!')
                return redirect(url_for('login'))

        # Logic for other roles like admin and teacher
        else:
            cursor.execute("SELECT * FROM users WHERE username=? AND role=?", (regno_or_username, role))
            user = cursor.fetchone()
            conn.close()

            if user and bcrypt.checkpw(password.encode('utf-8'), user[2].encode('utf-8')):
                session['username'] = regno_or_username  # Store username for login
                session['role'] = role
                session['user_id'] = user[0]
                
                if role == 'admin':
                    return redirect(url_for('admin_dashboard'))
                elif role == 'teacher':
                    return redirect(url_for('teacher_dashboard'))
            else:
                flash('Invalid credentials!')
                return redirect(url_for('login'))

    return render_template('login.html')



@app.route('/admin_dashboard')
def admin_dashboard():
    return render_template('admin_dashboard.html')

# Teacher Dashboard to view assigned classes and subjects attendance
@app.route('/teacher_dashboard', methods=['GET', 'POST'])
def teacher_dashboard():
    if 'username' not in session or session['role'] != 'teacher':
        return redirect(url_for('login'))

    teacher_id = session['user_id']  # Assuming teacher_id is stored in session after login
    conn = get_db_connection()

    # Fetch only the classes and subjects assigned to the teacher
    teacher_classes_subjects = conn.execute('''
        SELECT tsm.class_id, tsm.subject_id, c.name as class_name, s.name as subject_name
        FROM teacher_subject_mapping tsm
        JOIN classes c ON tsm.class_id = c.id
        JOIN subjects s ON tsm.subject_id = s.id
        WHERE tsm.teacher_id = ?
    ''', (teacher_id,)).fetchall()  # Note the comma to make teacher_id a tuple

    # If a specific class and subject are selected, filter the attendance
    class_id = request.args.get('class_id')
    subject_id = request.args.get('subject_id')
    date = request.args.get('date')

    attendance_records = []
    if class_id and subject_id:
        query = '''
            SELECT a.student_id, a.date, a.status, st.name as student_name
            FROM attendance a
            JOIN students st ON a.student_id = st.regno
            WHERE a.class = ? AND a.subject = ?
        '''
        params = (class_id, subject_id)

        if date:
            query += ' AND a.date = ?'
            params += (date,)

        # Fetch attendance records only for the assigned classes and subjects
        attendance_records = conn.execute(query, params).fetchall()

    conn.close()

    return render_template('teacher_dashboard.html', 
                           teacher_classes_subjects=teacher_classes_subjects, 
                           attendance_records=attendance_records)



@app.route('/student_dashboard', methods=['GET', 'POST'])
def student_dashboard():
    student_id = session.get('regno')  # Assuming regno is stored in session after login for students
    if not student_id:
        flash('You need to log in first.')
        return redirect(url_for('login'))

    conn = get_db_connection()

    # Fetch the student details
    student = conn.execute('SELECT * FROM students WHERE regno = ?', (student_id,)).fetchone()

    # Fetch attendance for the last 7 days (weekly view)
    weekly_records = conn.execute('''
        SELECT a.*, s.name as subject_name, c.name as class_name
        FROM attendance a
        JOIN subjects s ON a.subject = s.id
        JOIN classes c ON a.class = c.id
        WHERE a.student_id = ? AND a.date >= date('now', '-7 days')
    ''', (student_id,)).fetchall()

    # Fetch attendance for the last 30 days (monthly view)
    monthly_records = conn.execute('''
        SELECT a.*, s.name as subject_name, c.name as class_name
        FROM attendance a
        JOIN subjects s ON a.subject = s.id
        JOIN classes c ON a.class = c.id
        WHERE a.student_id = ? AND a.date >= date('now', '-30 days')
    ''', (student_id,)).fetchall()

    # Fetch all subjects the student is enrolled in
    subjects = conn.execute('SELECT * FROM subjects WHERE class_id IN (SELECT id FROM classes WHERE name = (SELECT course FROM students WHERE regno = ?))', (student_id,)).fetchall()

    # Handle subject-wise attendance filter (if user selects a subject)
    selected_subject_id = request.args.get('subject_id')
    subject_wise_records = []
    if selected_subject_id:
        subject_wise_records = conn.execute('''
            SELECT a.*, s.name as subject_name, c.name as class_name
            FROM attendance a
            JOIN subjects s ON a.subject = s.id
            JOIN classes c ON a.class = c.id
            WHERE a.student_id = ? AND a.subject = ?
        ''', (student_id, selected_subject_id)).fetchall()

    conn.close()

    return render_template('student_dashboard.html', student=student, weekly_records=weekly_records, 
                           monthly_records=monthly_records, subjects=subjects, subject_wise_records=subject_wise_records)



@app.route('/students')
def students():
    # Connect to the SQLite database
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    # Fetch all students from the 'students' table
    cursor.execute("SELECT regno, name, course, gender, dob, password, image_paths FROM students")
    students = cursor.fetchall()

    # Fetch all courses from the 'classes' table
    cursor.execute("SELECT name FROM classes")
    courses = cursor.fetchall()

    # Close the database connection
    conn.close()

    # Add an extra field for the photo sample status
    students_with_photos = []
    for student in students:
        regno, name, course, gender, dob, password, image_paths = student
        
        # Check if image_paths has data or is empty
        if image_paths and image_paths.strip():  # Check for non-empty image paths
            photo_sample_status = "Yes"
        else:
            photo_sample_status = "No"

        # Append photo sample status to the student's data
        student_with_photo_status = student + (photo_sample_status,)
        students_with_photos.append(student_with_photo_status)

    # Render the template with students and courses
    return render_template('student_detail.html', 
                           students=students_with_photos, 
                           courses=[course[0] for course in courses])

@app.route('/register_student', methods=['POST'])
def register_student():
    name = request.form['name']
    regno = request.form['regno']
    course = request.form['course']
    gender = request.form['gender']
    dob = request.form['dob']
    password = request.form['password']

    # Hashing password before storing it in the database
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    # Insert student data into the database
    cursor.execute('''INSERT INTO students (regno, name, course, gender, dob, password) 
                      VALUES (?, ?, ?, ?, ?, ?)''',
                   (regno, name, course, gender, dob, hashed_password))
    conn.commit()
    conn.close()
    flash(f'{regno} registered successfully')
    return redirect(url_for('students'))


@app.route('/update_student', methods=['POST'])
def update_student():
    regno = request.form['regno']
    name = request.form['name']
    course = request.form['course']
    gender = request.form['gender']
    dob = request.form['dob']
    password = request.form.get('password')  # Use .get() to avoid KeyError

    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    # Update password if provided
    if password:  
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        cursor.execute('''UPDATE students SET name=?, course=?, gender=?, dob=?, password=? 
                          WHERE regno=?''', (name, course, gender, dob, hashed_password, regno))
    else:
        cursor.execute('''UPDATE students SET name=?, course=?, gender=?, dob=? 
                          WHERE regno=?''', (name, course, gender, dob, regno))
    
    conn.commit()
    conn.close()
    flash(f'{regno} updated successfully')
    return redirect(url_for('students'))


@app.route('/delete_student/<regno>', methods=['DELETE'])
def delete_student(regno):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM students WHERE regno=?", (regno,))
        conn.commit()
        return '', 204  # Successful deletion returns no content
    except Exception as e:
        return str(e), 500
    finally:
        conn.close()

@app.route('/get_student/<regno>')
def get_student(regno):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM students WHERE regno=?", (regno,))
    student = cursor.fetchone()
    conn.close()
    if student:
        return jsonify({
            'regno': student[0],
            'name': student[1],
            'course': student[2],
            'gender': student[3],
            'dob': student[4]
        })
    return jsonify({})

@app.route('/capture_images/<student_id>', methods=['POST', 'GET'], endpoint='capture_student_images')
def capture_student_images(student_id):
    # Call the face_capture function to capture images
    image_dir = capture_faces(student_id)
    # Generate face embeddings for the captured images and store them in the database
    generate_and_store_face_embeddings(student_id)
    # Store the paths of the captured images in the database
    image_paths = ', '.join(os.listdir(image_dir))  # Create a comma-separated string of image paths

    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    
    # Fetch existing image paths for the student, if any
    cursor.execute("SELECT image_paths FROM students WHERE regno=?", (student_id,))
    existing_image_paths = cursor.fetchone()

    if existing_image_paths and existing_image_paths[0]:
        # If there are existing paths, append the new ones
        updated_image_paths = existing_image_paths[0] + ', ' + image_paths
    else:
        # If no existing paths, use the new paths
        updated_image_paths = image_paths
    
    # Update the image_paths field in the students table
    cursor.execute("UPDATE students SET image_paths=? WHERE regno=?", (updated_image_paths, student_id))
    conn.commit()
    conn.close()

    flash(f'Images and embeddings stored successfully for {student_id}')
    return redirect(url_for('students'))

@app.route('/create_subject', methods=['GET', 'POST'])
def create_subject():
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    
    # Fetch classes
    cursor.execute('SELECT * FROM classes')
    classes = cursor.fetchall()
    
    # Fetch subjects with associated class names
    cursor.execute('''
        SELECT subjects.id, subjects.name, classes.name AS class_name
        FROM subjects
        JOIN classes ON subjects.class_id = classes.id''')
    subjects = cursor.fetchall()
    
    print("Classes:", classes)  # Debug print
    print("Subjects:", subjects)  # Debug print
    
    conn.close()
    
    return render_template('create_subject.html', classes=classes, subjects=subjects)


# Route to create a new class
@app.route('/create_class', methods=['POST'])
def create_class():
    class_name = request.form['class_name']
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO classes (name) VALUES (?)', (class_name,))
    conn.commit()
    conn.close()
    return redirect(url_for('create_subject'))

# Route to create a new subject
@app.route('/add_subject', methods=['POST'])
def add_subject():
    subject_name = request.form['subject_name']
    class_id = request.form['class_id']
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO subjects (name, class_id) VALUES (?, ?)', (subject_name, class_id))
    conn.commit()
    conn.close()
    return redirect(url_for('create_subject'))

# Route to get class details for updating
@app.route('/get_class/<int:class_id>', methods=['GET'])
def get_class(class_id):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM classes WHERE id = ?', (class_id,))
    class_info = cursor.fetchone()
    conn.close()
    
    if class_info:
        return jsonify({'id': class_info[0], 'name': class_info[1]})
    return jsonify({'error': 'Class not found'}), 404

# Route to update a class
@app.route('/update_class', methods=['POST'])
def update_class():
    class_id = request.form['class_id']
    class_name = request.form['class_name']
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE classes SET name = ? WHERE id = ?', (class_name, class_id))
    conn.commit()
    conn.close()
    return redirect(url_for('create_subject'))

# Route to delete a class
@app.route('/delete_class/<int:class_id>', methods=['DELETE'])
def delete_class(class_id):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM classes WHERE id = ?', (class_id,))
    conn.commit()
    conn.close()
    return '', 204

# Route to get subject details for updating
@app.route('/get_subject/<int:subject_id>', methods=['GET'])
def get_subject(subject_id):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM subjects WHERE id = ?', (subject_id,))
    subject_info = cursor.fetchone()
    conn.close()
    
    if subject_info:
        return jsonify({'id': subject_info[0], 'name': subject_info[1]})
    return jsonify({'error': 'Subject not found'}), 404

# Route to update a subject
@app.route('/update_subject', methods=['POST'])
def update_subject():
    subject_id = request.form['subject_id']
    subject_name = request.form['subject_name']
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE subjects SET name = ? WHERE id = ?', (subject_name, subject_id))
    conn.commit()
    conn.close()
    return redirect(url_for('create_subject'))

# Route to delete a subject
@app.route('/delete_subject/<int:subject_id>', methods=['DELETE'])
def delete_subject(subject_id):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM subjects WHERE id = ?', (subject_id,))
    conn.commit()
    conn.close()
    return '', 204

@app.route('/subject_details')
def subject_details():
    conn = get_db_connection()
    
    # Fetch all teachers
    cursor = conn.execute("SELECT * FROM users WHERE role = 'teacher'")
    teachers = cursor.fetchall()

    # Fetch classes
    cursor = conn.execute('SELECT * FROM classes')
    classes = cursor.fetchall()

    # Fetch subjects
    cursor = conn.execute('SELECT * FROM subjects')
    subjects = cursor.fetchall()

    # Fetch existing assignments
    cursor = conn.execute('''
        SELECT ts.id, u.username AS teacher, c.name AS class_name, s.name AS subject_name
        FROM teacher_subject_mapping ts
        JOIN users u ON ts.teacher_id = u.id
        JOIN classes c ON ts.class_id = c.id
        JOIN subjects s ON ts.subject_id = s.id
    ''')
    assignments = cursor.fetchall()

    conn.close()
    return render_template('assign_subjects.html', teachers=teachers, classes=classes, subjects=subjects, assignments=assignments)

@app.route('/assign_subjects', methods=['GET', 'POST'])
def assign_subjects():
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))

    teacher_id = request.form['teacher_id']
    class_id = request.form['class_id']
    subject_id = request.form['subject_id']
    mapping_id = request.form.get('mapping_id')  # Hidden field for update (if any)

    conn = get_db_connection()
    cursor = conn.cursor()

    if mapping_id:
        # Update existing assignment
        cursor.execute('''
            UPDATE teacher_subject_mapping
            SET teacher_id = ?, class_id = ?, subject_id = ?
            WHERE id = ?
        ''', (teacher_id, class_id, subject_id, mapping_id))
        flash('Assignment updated successfully!')
    else:
        # Insert new assignment
        cursor.execute('''
            INSERT INTO teacher_subject_mapping (teacher_id, class_id, subject_id)
            VALUES (?, ?, ?)
        ''', (teacher_id, class_id, subject_id))
        flash('Subject assigned to teacher successfully!')

    conn.commit()
    conn.close()

    return redirect(url_for('subject_details'))

@app.route('/delete_assignment/<int:id>')
def delete_assignment(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Delete the assignment
    cursor.execute('DELETE FROM teacher_subject_mapping WHERE id = ?', (id,))
    conn.commit()
    conn.close()

    flash('Assignment deleted successfully!')
    return redirect(url_for('subject_details'))

@app.route('/delete_faculty/<username>', methods=['DELETE'])
def delete_faculty(username):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM users WHERE username=?", (username,))
        conn.commit()
        return '', 204
    except Exception as e:
        return str(e), 500
    finally:
        conn.close()

@app.route('/faculty_details')
def faculty_details():
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute("SELECT username, role FROM users WHERE role='teacher'")
    faculties = cursor.fetchall()
    # Fetch classes
    cursor.execute('SELECT * FROM classes')
    classes = cursor.fetchall()
    
    # Fetch subjects with associated class names
    cursor.execute('''
        SELECT subjects.id, subjects.name, classes.name AS class_name
        FROM subjects
        JOIN classes ON subjects.class_id = classes.id
    ''')
    subjects = cursor.fetchall()
    conn.close()
    
    formatted_faculties = [{'username': f[0], 'role': f[1]} for f in faculties]
    
    return render_template('register.html', faculties=formatted_faculties,classes=classes, subjects=subjects)

@app.route('/register_staff', methods=['POST'])
def register_staff():
    username = request.form['username']
    password = request.form['password']
    

    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", 
                       (username, hashed_password, 'teacher'))
        conn.commit()
        flash('Staff registered successfully!')
    except sqlite3.IntegrityError:
        flash('Username already exists!')
    conn.close()
    
    return redirect(url_for('faculty_details'))

@app.route('/update_faculty', methods=['POST'])
def update_faculty():
    username = request.form['username']
    new_password = request.form.get('password')
    subjects = request.form['subjects']
    classes_handled = request.form['classesHandled']
    
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    try:
        if new_password:  # Only hash the new password if it's not empty
            hashed_password = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            cursor.execute("UPDATE users SET password=? WHERE username=?",
                           (hashed_password, username))

        conn.commit()
        flash('Faculty password updated successfully!')
    except Exception as e:
        flash('An error occurred while updating faculty: ' + str(e))
    finally:
        conn.close()
    return redirect(url_for('faculty_details'))

@app.route('/get_faculty/<username>')
def get_faculty(username):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()
    cursor.execute("SELECT username FROM users WHERE username=?", (username,))
    faculty = cursor.fetchone()
    conn.close()

    if faculty:
        return jsonify({
            'username': faculty[0]
            
        })
    return jsonify({})



# Logout route
@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully!')
    return redirect(url_for('login'))

# Fetch class-wise attendance report
@app.route('/attendance_report',methods=['GET','POST'])
def attendance_report():
    # Add logic to fetch attendance reports
    return render_template('attendance_report.html')

@app.route('/attendance', methods=['GET', 'POST'])
def attendance():
    class_id = request.args.get('class_id')  # Get selected class ID from the request
    subject_id = request.args.get('subject_id')  # Get selected subject ID from the request
    date = request.args.get('date')  # Get the date from the request
    conn = get_db_connection()
    
    attendance_records = []  # Default empty records if no query is performed

    if class_id and subject_id and date:
        # Query to fetch attendance records based on selected class, date, and subject
        query = '''
            SELECT a.student_id, a.date, a.time, a.status, s.name as student_name, c.name as class_name, sub.name as subject_name
            FROM attendance a
            JOIN students s ON a.student_id = s.regno
            JOIN classes c ON s.course = c.name
            JOIN subjects sub ON sub.class_id = c.id AND sub.id = a.subject
            WHERE c.id = ? AND sub.id = ? AND a.date = ?
        '''
        attendance_records = conn.execute(query, (class_id, subject_id, date)).fetchall()
        print("No records found" if not attendance_records else attendance_records)

    # Fetch all classes and subjects to populate dropdowns
    classes = conn.execute('SELECT * FROM classes').fetchall()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()

    conn.close()

    return render_template('attendance.html', attendance_records=attendance_records, classes=classes, subjects=subjects)

# Teacher views attendance for the classes they handle
@app.route('/teacher_view_attendance')
def teacher_view_attendance():
    # Add logic for teacher to view attendance
    return render_template('teacher_attendance.html')

# Student views their attendance history
@app.route('/student_attendance_history')
def student_attendance_history():
    # Add logic for student to view attendance history
    return render_template('student_attendance.html')

def get_db_connection():
    conn = sqlite3.connect('attendance.db')
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/create_schedule', methods=['GET', 'POST'])
def create_schedule():
    conn = get_db_connection()

    # Fetch classes and subjects for the form
    classes = conn.execute('SELECT * FROM classes').fetchall()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()

    if request.method == 'POST':
        schedule_name = request.form['schedule_name']
        time = request.form['time']  # Time in HH:MM format
        repetition = request.form['repetition']  # Daily or Weekly
        class_id = request.form['classesHandled']
        subject_id = request.form['subjects']
        action = request.form['action']  # Capturing the action field
        
        # Insert into the schedules table
        conn.execute('''
            INSERT INTO schedules (schedule_name, time, repetition, action, class_id, subject_id) 
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (schedule_name, time, repetition, action, class_id, subject_id))

        conn.commit()
        conn.close()

        flash(f'Schedule {schedule_name} created successfully!')
        return redirect('/schedules')

    conn.close()
    return render_template('schedules.html', classes=classes, subjects=subjects)




# View all schedules
@app.route('/schedules')
def schedules():
    conn = get_db_connection()

    # Fetch classes and subjects
    classes = conn.execute('SELECT * FROM classes').fetchall()
    subjects = conn.execute('''
        SELECT subjects.id, subjects.name, classes.name AS class_name 
        FROM subjects 
        JOIN classes ON subjects.class_id = classes.id
    ''').fetchall()

    # Fetch schedules with their class and subject names
    schedules = conn.execute('''
        SELECT s.id, s.schedule_name, s.time, s.repetition, s.action, c.name AS class_name, sub.name AS subject_name
        FROM schedules s
        JOIN classes c ON s.class_id = c.id
        JOIN subjects sub ON s.subject_id = sub.id
    ''').fetchall()

    conn.close()

    return render_template('schedules.html', schedules=schedules, classes=classes, subjects=subjects)



# Update a schedule
@app.route('/edit_schedule/<int:id>', methods=['GET', 'POST'])
def edit_schedule(id):
    conn = get_db_connection()
    
    # Fetch current schedule, classes, and subjects for the form
    schedule = conn.execute('SELECT * FROM schedules WHERE id = ?', (id,)).fetchone()
    classes = conn.execute('SELECT * FROM classes').fetchall()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()

    if request.method == 'POST':
        schedule_name = request.form['schedule_name']
        time = request.form['time']  # Time in HH:MM format
        repetition = request.form['repetition']  # Daily or Weekly
        class_id = request.form['classesHandled']
        subject_id = request.form['subjects']
        action = request.form['action']  # Capturing the action field
        
        # Update the schedule in the database
        conn.execute('''
            UPDATE schedules 
            SET schedule_name = ?, time = ?, repetition = ?, action = ?, class_id = ?, subject_id = ? 
            WHERE id = ?
        ''', (schedule_name, time, repetition, action, class_id, subject_id, id))
        
        conn.commit()
        conn.close()

        flash(f'Schedule {schedule_name} updated successfully!')
        return redirect('/schedules')

    conn.close()
    return render_template('schedules.html', schedule=schedule, classes=classes, subjects=subjects)


# Delete a schedule
@app.route('/delete_schedule/<int:id>', methods=['POST'])
def delete_schedule(id):
    conn = get_db_connection()
    conn.execute('DELETE FROM schedules WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    flash('Schedule deleted successfully!')
    return redirect('/schedules')

# Function to start the schedule in a thread
def run_schedule():
    """Run the scheduling process in its own loop."""
    schedule_jobs()  # Setup jobs
    while True:
        schedule.run_pending()  # Run pending scheduled jobs
        time.sleep(0.1)  # Sleep briefly to avoid high CPU usage

# Flask app runner
def run_flask_app():
    """Run the Flask app."""
    init_db()
    app.run(debug=True, use_reloader=False)  # Disable use_reloader to avoid double-threading issues

# Main entry point
if __name__ == '__main__':
    # Create two threads: one for Flask and one for the scheduler
    flask_thread = threading.Thread(target=run_flask_app)
    scheduler_thread = threading.Thread(target=run_schedule)
    Thread(target=refresh_schedules, daemon=True).start() 
    print("Scheduler running...")
    # Start both threads
    flask_thread.start()
    scheduler_thread.start()

    # Keep both threads running
    flask_thread.join()
    scheduler_thread.join()