import sqlite3
import os
import numpy as np
import cv2
import face_recognition
from datetime import datetime
import time

# Generate and store face embeddings function
def generate_and_store_face_embeddings(student_id):
    image_dir = f'static/uploads/{student_id}'
    embeddings = []

    if not os.path.exists(image_dir):
        print(f"Image directory for student ID {student_id} not found.")
        return

    for filename in os.listdir(image_dir):
        img_path = os.path.join(image_dir, filename)
        image = face_recognition.load_image_file(img_path)

        # Detect face locations
        face_locations = face_recognition.face_locations(image)
        face_encodings = face_recognition.face_encodings(image, face_locations)

        # Store the face encoding if found
        if face_encodings:
            embeddings.append(face_encodings[0])
        else:
            print(f"No face detected in image {filename}")

    # Check if embeddings were successfully generated
    if not embeddings:
        print(f"No valid face embeddings found for student ID {student_id}.")
        return

    # Average multiple embeddings to create a single embedding (optional)
    averaged_embedding = np.mean(embeddings, axis=0)

    # Ensure the embedding is 128-dimensional
    if averaged_embedding.shape[0] != 128:
        print(f"Error: The embedding for student ID {student_id} is not 128-dimensional.")
        return

    # Store the averaged embedding in the database
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    # Check if student already exists in the database to prevent duplicate entries
    cursor.execute("SELECT * FROM embeddings WHERE student_id = ?", (student_id,))
    result = cursor.fetchone()

    if result:
        print(f"Student ID {student_id} already has embeddings stored. Updating the entry.")
        cursor.execute("UPDATE embeddings SET embedding = ? WHERE student_id = ?",
                       (averaged_embedding.tobytes(), student_id))
    else:
        cursor.execute("INSERT INTO embeddings (student_id, embedding) VALUES (?, ?)",
                       (student_id, averaged_embedding.tobytes()))  # Store as binary data
    
    conn.commit()
    conn.close() 

    print(f"Stored face embedding for student ID {student_id}.")


# Real-time attendance marking


def mark_attendance(class_id, subject_id):
    conn = sqlite3.connect('attendance.db')
    cursor = conn.cursor()

    # Load the registered embeddings and their respective classes
    cursor.execute("SELECT student_id, embedding FROM embeddings")
    registered_embeddings = cursor.fetchall()

    if not registered_embeddings:
        print("No registered embeddings found in the database.")
        conn.close()
        return

    # Capture real-time image from the camera
    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not camera.isOpened():
        print("Error: Could not access the camera.")
        return

    start_time = time.time()
    display_duration = 60  # seconds
    marked_students = set()  # Track students marked in this session

    while True:
        ret, frame = camera.read()
        if not ret:
            print("Error: Failed to capture a frame from the camera.")
            camera.release()
            return

        face_locations = face_recognition.face_locations(frame)
        face_encodings = face_recognition.face_encodings(frame, face_locations)

        if face_encodings:
            for face_encoding, face_location in zip(face_encodings, face_locations):
                student_found = False
                for student_id, embedding_blob in registered_embeddings:
                    stored_embedding = np.frombuffer(embedding_blob, dtype=np.float64)

                    distance = np.linalg.norm(face_encoding - stored_embedding)
                    if distance < 0.4:
                        # Check if the student belongs to the scheduled class
                        cursor.execute("SELECT course FROM students WHERE regno = ?", (student_id,))
                        student_class = cursor.fetchone()[0]
                        cursor.execute("SELECT id FROM classes WHERE name = ?", (student_class,))
                        studentclass = cursor.fetchone()[0]

                        if studentclass == class_id:  # Match class_id with student's class
                            # Check if the student has already been marked in this session
                            if student_id not in marked_students:
                                # Mark attendance
                                cursor.execute(
                                    "INSERT INTO attendance (student_id, date, time, class, subject, status) VALUES (?,?,?,?,?,?)",
                                    (student_id, datetime.now().strftime('%Y-%m-%d'), datetime.now().strftime('%H:%M:%S'), class_id, subject_id, 'Present'))
                                conn.commit()
                                print(f"Marked present for student ID {student_id}")

                                # Draw a rectangle around the face and display the regno
                                (top, right, bottom, left) = face_location
                                cv2.rectangle(frame, (left, top), (right, bottom), (0, 255, 0), 2)
                                cv2.putText(frame, str(student_id), (left, top - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

                                # Add the student ID to the marked set
                                marked_students.add(student_id)
                            else:
                                print(f"Student ID {student_id} has already been marked in this session.")

                        else:
                            print(f"Student ID {student_id} does not belong to the scheduled class.")
                        student_found = True
                        break  # Stop comparing after the first match

                if not student_found:
                    print("No matching student found for the detected face.")

        # Display the live feed with recognized IDs
        cv2.imshow("Live Attendance Feed", frame)

        # Check if the display duration has passed
        if time.time() - start_time > display_duration:
            break

        # Break the loop if 'q' is pressed
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    camera.release()
    cv2.destroyAllWindows()
    conn.close()
