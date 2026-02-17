import schedule
import time
import sqlite3
from threading import Thread
from face_recognition_module import mark_attendance  # Assuming this handles the attendance marking

def get_db_connection():
    """Get a connection to the SQLite database."""
    try:
        conn = sqlite3.connect('attendance.db')
        conn.row_factory = sqlite3.Row  # To get results as dictionary-like rows
        return conn
    except sqlite3.Error as e:
        print(f"Database connection error: {e}")
        return None

def schedule_jobs():
    """Schedule jobs based on database entries."""
    conn = get_db_connection()
    if conn is None:
        print("Error: Unable to connect to database.")
        return  # Exit if the connection could not be established

    try:
        schedules = conn.execute('SELECT * FROM schedules').fetchall()  # Fetch schedules from the DB
        for sched in schedules:
            time_str = sched['time']  # Assuming 'time' is in format 'HH:MM'
            repetition = sched['repetition'].lower()
            action = sched['action']
            class_id = sched['class_id']
            subject_id = sched['subject_id']

            # Validate time format (HH:MM)
            if not validate_time_format(time_str):
                print(f"Invalid time format: {time_str}")
                continue  # Skip invalid time entries

            # Schedule based on repetition type
            if repetition == 'daily':
                schedule.every().day.at(time_str).do(execute_action, action, class_id, subject_id)
                print(f"Scheduled daily job for {action} at {time_str}")
            elif repetition == 'weekly':
                schedule.every().week.at(time_str).do(execute_action, action, class_id, subject_id)
                print(f"Scheduled weekly job for {action} at {time_str}")
            else:
                print(f"Unknown repetition type: {repetition}")

    except sqlite3.Error as e:
        print(f"Error fetching schedules: {e}")

    finally:
        conn.close()

def validate_time_format(time_str):
    """Validate time format (HH:MM)."""
    try:
        time.strptime(time_str, '%H:%M')  # Validate the time string
        return True
    except ValueError:
        return False

def execute_action(action, class_id, subject_id):
    """Execute the scheduled action."""
    try:
        if action == 'mark_attendance':
            print("Executing: mark_attendance")
            mark_attendance(class_id, subject_id)  # Call your face recognition attendance function
        else:
            print(f"Unknown action: {action}")
    except Exception as e:
        print(f"Error executing action {action}: {e}")

def refresh_schedules():
    """Periodically refresh the scheduled jobs from the database."""
    while True:
        print("Refreshing schedules from the database...")
        schedule.clear()  # Clear all existing jobs
        schedule_jobs()  # Re-schedule jobs from the database
        time.sleep(60)  # Refresh every minute

def run_scheduler():
    """Run the scheduler in a loop."""
    while True:
        schedule.run_pending()  # Run all scheduled jobs
        time.sleep(1)  # Wait 1 second before checking again

if __name__ == "__main__":
    schedule_jobs()  # Load jobs from the database
    run_scheduler()  # Start the scheduler loop
