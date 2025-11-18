import serial
import pynmea2
import time

def test_gps_raw():
    try:
                # Using /dev/serial0 for GPIO 15/RXD (Pin 10)
        ser = serial.Serial('/dev/ttyS0', 4800, timeout=1, bytesize=serial.EIGHTBITS,
                        parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE)
        print("GPS Serial port opened successfully")
        print("Waiting for GPS data (press Ctrl+C to stop)...")
        
        while True:
            try:
                line = ser.readline().decode('utf-8')
                if line.startswith('$'):
                    print(f"Raw GPS data: {line.strip()}")
                    if line.startswith('$GNGLL') or line.startswith('$GPGLL'):
                        msg = pynmea2.parse(line)
                        if msg.latitude != 0.0 and msg.longitude != 0.0:  # Only show when we have real coordinates
                            print(f"Parsed location: Lat: {msg.latitude}, Lon: {msg.longitude}")
                            maps_url = f"https://www.google.com/maps?q={msg.latitude},{msg.longitude}"
                            print(f"Google Maps Link: {maps_url}")
            except UnicodeDecodeError:
                continue
            except Exception as e:
                print(f"Error parsing GPS data: {e}")
                
    except serial.SerialException as e:
        print(f"Error opening GPS serial port: {e}")
        print("Please check if:")
        print("1. You have enabled serial port in raspi-config")
        print("2. The connections are correct (TX to Pin 10/GPIO 15)")
        print("3. You have the right permissions to access the serial port")
    except KeyboardInterrupt:
        print("\nStopping GPS test...")
    finally:
        try:
            ser.close()
            print("Serial port closed")
        except:
            pass

if __name__ == "__main__":
    test_gps_raw()