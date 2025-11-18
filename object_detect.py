from edge_tpu_silva import process_detection
import cv2, time
import numpy as np
from ultralytics import YOLO

# Model and image size
imgsz = 240
model = YOLO(model='best_full_integer_quant_edgetpu.tflite', task="detect", verbose=False)

# Initialize webcam (change index if needed)
cap = cv2.VideoCapture(0)

with open("coco.txt", "r") as f:
    labels = [line.strip() for line in f.readlines()]


if not cap.isOpened():
    print("Error: Could not open webcam.")
    exit()

while True:
    ret, frame = cap.read()
    if not ret:
        print("Failed to grab frame")
        break

    input_frame = frame[:, :, :3]

    # Run object detection
    outs = model.predict(
        source=input_frame,
        conf=0.5,
        imgsz=imgsz,
        verbose=False,
        stream=False,
        show=False,  # Disable built-in display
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

    # Headless mode - no display (comment out if using SSH with X11 forwarding)
    # cv2.imshow("Live Detection", frame)
    # if cv2.waitKey(1) == 27:
    #     break

cap.release()
cv2.destroyAllWindows()
