import os
import cv2

def capture_faces(student_id):
    # Define the directory to save images
    image_dir = f'static/uploads/{student_id}'
    if not os.path.exists(image_dir):
        os.makedirs(image_dir)

    # Initialize the camera
    camera = cv2.VideoCapture(0)

    # Capture images from multiple angles
    angles = ['front', 'left', 'right', 'up', 'down']
    count = 0
    total_images = 50
    
    while count < total_images:  # Capture 50 images in total
        for angle in angles:
            print(f"Capturing {angle} angle...")

            # Capture images for each angle
            ret, frame = camera.read()
            if not ret:
                print("Failed to grab frame")
                break
            # Show the live camera feed
            cv2.imshow("Live Camera Feed", frame)

            # Save the image with an incremented name
            image_path = os.path.join(image_dir, f'{student_id}_{angle}_{count}.jpg')
            cv2.imwrite(image_path, frame)
            count += 1

            # Check if the 'q' key is pressed or the count has reached the total
            if cv2.waitKey(1) & 0xFF == ord('q') or count >= total_images:
                break

            if count >= total_images:  # Stop capturing after 50 images
                break

    # Release the camera
    camera.release()
    cv2.destroyAllWindows()
    # Return the final image directory path
    return image_dir



