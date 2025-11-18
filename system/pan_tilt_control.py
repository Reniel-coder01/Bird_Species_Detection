from adafruit_servokit import ServoKit
import time

class PanTiltController:
    def __init__(self):
        self.kit = ServoKit(channels=16)
        self.pan_servo = 0  # Pan servo channel
        self.tilt_servo = 1  # Tilt servo channel
        self.min_angle = 0
        self.max_angle = 180
        self.step_delay = 0.008
        
        # Initialize servos to center position
        self.center_servos()
    
    def center_servos(self):
        """Center both pan and tilt servos"""
        self.kit.servo[self.pan_servo].angle = 90
        self.kit.servo[self.tilt_servo].angle = 90
        time.sleep(0.5)
    
    def set_servo_angle(self, servo_num, angle):
        """Set a specific servo to a specific angle"""
        angle = max(self.min_angle, min(self.max_angle, angle))
        self.kit.servo[servo_num].angle = angle
        
    def sweep_servo(self, servo_num, start_angle, end_angle, step=1):
        """Sweep a servo from start_angle to end_angle"""
        if start_angle < end_angle:
            range_values = range(start_angle, end_angle + 1, abs(step))
        else:
            range_values = range(start_angle, end_angle - 1, -abs(step))
            
        for angle in range_values:
            self.set_servo_angle(servo_num, angle)
            time.sleep(self.step_delay)
    
    def auto_scan(self):
        """Perform automatic scanning pattern"""
        # Pan sweep
        self.sweep_servo(self.pan_servo, 0, 180)
        self.sweep_servo(self.pan_servo, 180, 0)
        
        # Tilt sweep
        self.sweep_servo(self.tilt_servo, 45, 135)
        self.sweep_servo(self.tilt_servo, 135, 45)
    
    def manual_move(self, pan_angle=None, tilt_angle=None):
        """Manually move servos to specific angles"""
        if pan_angle is not None:
            self.set_servo_angle(self.pan_servo, pan_angle)
        if tilt_angle is not None:
            self.set_servo_angle(self.tilt_servo, tilt_angle)

# Example usage
if __name__ == "__main__":
    controller = PanTiltController()
    
    # Example of auto scanning
    print("Starting auto scan...")
    controller.auto_scan()
    
    # Example of manual control
    print("Moving to specific position...")
    controller.manual_move(pan_angle=45, tilt_angle=90)
    time.sleep(1)
    
    # Return to center
    print("Centering servos...")
    controller.center_servos()