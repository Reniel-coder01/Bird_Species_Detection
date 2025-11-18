import cv2
import time
import numpy as np
from ultralytics import YOLO

# Model and image size
imgsz = 240
# Use absolute paths for model and labels to avoid relative-path issues
MODEL_PATH = '/home/pi/Webapp/Bird_Detection.tflite'
LABELS_PATH = '/home/pi/Webapp/Bird_classes.txt'
model = YOLO(model=MODEL_PATH, task="detect", verbose=False)

# Initialize both cameras
cap1 = cv2.VideoCapture(0)  # Camera 1 (index 0)
cap2 = cv2.VideoCapture(2)  # Camera 2 (index 2)

with open(LABELS_PATH, "r") as f:
    labels = [line.strip() for line in f.readlines()]

# Check if cameras opened successfully
if not cap1.isOpened():
    print("Error: Could not open Camera 1 (index 0)")
    exit()
if not cap2.isOpened():
    print("Error: Could not open Camera 2 (index 2)")
    cap1.release()
    exit()

def process_frame(frame, camera_name):
    if frame is None:
        return None
        
    input_frame = frame[:, :, :3]

    # Run object detection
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
            obj_cls, conf, bb = (
                int(box.cls.numpy()[0]),
                box.conf.numpy()[0],
                box.xyxy.numpy()[0],
            )
            label = labels[obj_cls]
            x1, y1, x2, y2 = map(int, bb)

            # Draw bounding box and label
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f"{label} {conf:.2f}", (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

    # Add camera label to frame
    cv2.putText(frame, camera_name, (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
    
    return frame

try:
    while True:
        # Read frames from both cameras
        ret1, frame1 = cap1.read()
        ret2, frame2 = cap2.read()

        if not ret1 or not ret2:
            print("Failed to grab frame from one or both cameras")
            break

        # Process both frames
        processed_frame1 = process_frame(frame1, "Camera 1")
        processed_frame2 = process_frame(frame2, "Camera 2")

        if processed_frame1 is not None and processed_frame2 is not None:
            # Stack frames horizontally
            combined_frame = np.hstack((processed_frame1, processed_frame2))
            
            # Show combined frame
            cv2.imshow("Dual Camera Detection", combined_frame)

        # Exit on ESC key
        if cv2.waitKey(1) == 27:
            break

finally:
    # Clean up
    cap1.release()
    cap2.release()
    cv2.destroyAllWindows()