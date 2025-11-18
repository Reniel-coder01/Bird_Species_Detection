import os
import serial
from serial.tools import list_ports
import pynmea2
import time
try:
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut
    _GEOPY_AVAILABLE = True
except Exception:
    Nominatim = None
    GeocoderTimedOut = Exception
    _GEOPY_AVAILABLE = False

class GPSModule:
    def __init__(self, port='/dev/serial0', baudrate=9600, simulate=False, 
                 sat_acquire_timeout=120, fix_timeout=15):
        """Initialize GPS module.
        
        Args:
            port: Serial port path (default /dev/serial0)
            baudrate: Serial baud rate (default 9600)
            simulate: If True, no serial device opened
            sat_acquire_timeout: Max seconds to wait for acquiring satellites (default 120s - 2 minutes)
            fix_timeout: Max seconds to wait for a valid coordinate fix (default 15s)
        """
        self.port = port
        self.baudrate = baudrate
        self.serial_connection = None
        self.sat_acquire_timeout = sat_acquire_timeout  # Aggressive: 120s (2 min) to find satellites
        self.fix_timeout = fix_timeout  # 15s to get valid coordinates
        if _GEOPY_AVAILABLE and Nominatim is not None:
            self.geolocator = Nominatim(user_agent="bird_detection_system")
        else:
            self.geolocator = None
        self.simulate = simulate

    def connect(self):
        if self.simulate:
            print("GPS running in simulate mode — no serial port opened.")
            return True

        # Try the requested port first (if it exists)
        candidates = []
        if self.port:
            candidates.append(self.port)

        # Add detected serial ports
        try:
            ports = list(list_ports.comports())
            for p in ports:
                candidates.append(p.device)
        except Exception:
            # If listing ports fails, still proceed with default candidate list
            pass

        # Add typical fallback names (no duplicates)
        fallback = ['/dev/ttyAMA0', '/dev/ttyS0', '/dev/ttyUSB0', '/dev/ttyACM0', '/dev/serial0']
        for f in fallback:
            if f not in candidates:
                candidates.append(f)

        tried = []
        for c in candidates:
            if not c or c in tried:
                continue
            tried.append(c)
            try:
                # quick existence check for device file when appropriate
                if c.startswith('/dev') and not os.path.exists(c):
                    # skip non-existing device files
                    continue
                print(f"Trying GPS port: {c} @ {self.baudrate}bps")
                self.serial_connection = serial.Serial(c, self.baudrate, timeout=1)
                self.port = c
                print(f"Connected to GPS on {c}")
                return True
            except serial.SerialException as e:
                # keep trying other candidates
                print(f"Could not open {c}: {e}")
            except Exception as e:
                print(f"Error opening {c}: {e}")

        # If we get here no port worked
        print("Error connecting to GPS: no usable serial port found.\n" \
              "Checked candidates: {}".format(tried))
        print("Make sure the GPS is connected, the serial interface is enabled, and permissions are correct (e.g., add your user to 'dialout').")
        return False

    def wait_for_satellites(self, min_sats=4, verbose=True):
        """Aggressively wait for GPS to acquire minimum satellites.
        
        Args:
            min_sats: Minimum satellites required (default 4)
            verbose: Print progress messages
            
        Returns:
            dict with final status or None if timeout
        """
        if not self.serial_connection:
            return None
        
        if verbose:
            print(f"⏳ Waiting for {min_sats}+ satellites (timeout: {self.sat_acquire_timeout}s)...")
        
        try:
            timeout_deadline = time.time() + self.sat_acquire_timeout
            last_sat_count = 0
            
            while time.time() < timeout_deadline:
                raw = self.serial_connection.readline()
                if not raw:
                    continue
                try:
                    line = raw.decode('utf-8', errors='ignore').strip()
                except Exception:
                    continue

                if not line.startswith('$'):
                    continue
                try:
                    msg = pynmea2.parse(line)
                except pynmea2.ParseError:
                    continue

                # Check GGA for satellite count
                if hasattr(msg, 'sentence_type') and msg.sentence_type == 'GGA':
                    num_sats_str = getattr(msg, 'num_sats', '0')
                    num_sats = int(num_sats_str) if num_sats_str else 0
                    
                    # Print progress if sat count changed
                    if num_sats != last_sat_count:
                        last_sat_count = num_sats
                        remaining = int(timeout_deadline - time.time())
                        if verbose:
                            print(f"  [{remaining}s left] Satellites: {num_sats}/{min_sats}")
                    
                    # Success: we have enough satellites
                    if num_sats >= min_sats:
                        if verbose:
                            print(f"✓ Acquired {num_sats} satellites!")
                        return {
                            'sat_count': num_sats,
                            'acquired': True,
                            'timeout_used': self.sat_acquire_timeout - (timeout_deadline - time.time())
                        }
            
            # Timeout reached
            if verbose:
                print(f"⏱ Timeout: could not acquire {min_sats} satellites (got {last_sat_count} max)")
            return {'sat_count': last_sat_count, 'acquired': False, 'timeout_used': self.sat_acquire_timeout}
            
        except Exception as e:
            if verbose:
                print(f"⚠ Error waiting for satellites: {e}")
            return None

    def read_gps_status(self, timeout=None):
        """Read and parse GPS status (satellites, fix quality, HDOP) from NMEA sentences.
        Returns dict: {sat_count, fix_quality, hdop, status_msg}
        
        Args:
            timeout: Read timeout in seconds (default: self.sat_acquire_timeout)
        """
        if not self.serial_connection:
            return {'sat_count': 0, 'fix_quality': 0, 'hdop': None, 'status_msg': 'No connection'}

        timeout = timeout or self.sat_acquire_timeout

        try:
            timeout_deadline = time.time() + timeout
            while time.time() < timeout_deadline:
                raw = self.serial_connection.readline()
                if not raw:
                    continue
                try:
                    line = raw.decode('utf-8', errors='ignore').strip()
                except Exception:
                    continue

                if not line.startswith('$'):
                    continue
                try:
                    msg = pynmea2.parse(line)
                except pynmea2.ParseError:
                    continue

                # Extract from GGA (fix quality and satellite count)
                if hasattr(msg, 'sentence_type') and msg.sentence_type == 'GGA':
                    num_sats_str = getattr(msg, 'num_sats', '0')
                    num_sats = int(num_sats_str) if num_sats_str else 0
                    fix_type = getattr(msg, 'fix_type', None)
                    hdop = getattr(msg, 'horizontal_dil', None)
                    lat = getattr(msg, 'latitude', None)
                    lon = getattr(msg, 'longitude', None)
                    
                    if fix_type and lat and lon:
                        return {'sat_count': num_sats, 'fix_quality': fix_type, 'hdop': hdop, 
                                'status_msg': f'✓ Fix OK (sat={num_sats}, HDOP={hdop})'}
                    elif num_sats >= 4:
                        return {'sat_count': num_sats, 'fix_quality': 0, 'hdop': hdop, 
                                'status_msg': f'⊙ {num_sats} satellites - processing fix...'}
                    elif num_sats > 0:
                        return {'sat_count': num_sats, 'fix_quality': 0, 'hdop': hdop, 
                                'status_msg': f'⊙ Acquiring... ({num_sats} satellites visible)'}
                    else:
                        return {'sat_count': 0, 'fix_quality': 0, 'hdop': None, 
                                'status_msg': '✗ No satellites detected'}

                # Extract from RMC (status A=active/valid, V=void/invalid)
                if hasattr(msg, 'sentence_type') and msg.sentence_type == 'RMC':
                    rmc_status = getattr(msg, 'status', None)
                    if rmc_status == 'V':
                        return {'sat_count': 0, 'fix_quality': 0, 'hdop': None, 
                                'status_msg': '✗ No valid fix (status=V)'}
                    elif rmc_status == 'A':
                        lat = getattr(msg, 'latitude', None)
                        lon = getattr(msg, 'longitude', None)
                        if lat and lon:
                            return {'sat_count': 0, 'fix_quality': 1, 'hdop': None, 
                                    'status_msg': '✓ Fix active (RMC)'}

            return {'sat_count': 0, 'fix_quality': 0, 'hdop': None, 
                    'status_msg': f'⊙ Checking... (no fresh GGA/RMC in {timeout}s)'}
        except Exception as e:
            return {'sat_count': 0, 'fix_quality': 0, 'hdop': None, 
                    'status_msg': f'⚠ Error: {e}'}

    def read_coordinates(self, timeout=None):
        """Read and return first valid latitude/longitude pair.
        
        Args:
            timeout: Read timeout in seconds (default: self.fix_timeout)
        """
        if self.simulate:
            return None, None

        if not self.serial_connection:
            return None, None

        timeout = timeout or self.fix_timeout

        try:
            # Keep reading lines and try to parse any NMEA sentence that contains
            # latitude/longitude (GLL, GGA, RMC, etc.)
            timeout_deadline = time.time() + timeout
            while time.time() < timeout_deadline:
                raw = self.serial_connection.readline()
                if not raw:
                    continue
                try:
                    line = raw.decode('utf-8', errors='ignore').strip()
                except Exception:
                    continue

                if not line.startswith('$'):
                    continue
                try:
                    msg = pynmea2.parse(line)
                except pynmea2.ParseError:
                    continue

                # Some sentence types may not have lat/lon attributes
                lat = getattr(msg, 'latitude', None)
                lon = getattr(msg, 'longitude', None)
                if lat and lon and (lat != 0.0 or lon != 0.0):  # Reject 0,0 (invalid)
                    return lat, lon

            # timed out reading coordinates
            return None, None
        except Exception as e:
            print(f"Error reading GPS data: {e}")
            return None, None

    def get_location_name(self, latitude, longitude):
        if latitude is None or longitude is None:
            return "Location unavailable"
        if not self.geolocator:
            return "[geopy not installed: install requirements to get location names]"

        try:
            location = self.geolocator.reverse((latitude, longitude), language='en')
            if location:
                address = location.raw.get('address', {})
                # Format: [Barangay/Village, City/Municipality, Province]
                location_parts = []
                
                # Get barangay or suburb
                barangay = address.get('suburb') or address.get('village') or address.get('neighbourhood')
                if barangay:
                    location_parts.append(barangay)
                
                # Get city or municipality
                city = address.get('city') or address.get('town') or address.get('municipality')
                if city:
                    location_parts.append(city)
                
                # Get province or state
                province = address.get('state') or address.get('province')
                if province:
                    location_parts.append(province)
                
                if location_parts:
                    return f"[{', '.join(location_parts)}]"
            
            return "[Location details unavailable]"
            
        except GeocoderTimedOut:
            return "[Location service timeout]"
        except Exception as e:
            print(f"Error getting location name: {e}")
            return "[Location error]"

    def get_current_location(self):
        """Get current location as a formatted string"""
        lat, lon = self.read_coordinates()
        if lat is not None and lon is not None:
            return self.get_location_name(lat, lon)
        return "[GPS signal unavailable]"

    def close(self):
        if self.serial_connection:
            self.serial_connection.close()

# Test function
def test_gps():
    # Allow running tests with env vars: GPS_PORT, GPS_BAUD, GPS_SIMULATE, GPS_VERBOSE, GPS_SAT_TIMEOUT, GPS_FIX_TIMEOUT
    port = os.environ.get('GPS_PORT', None)
    baud = int(os.environ.get('GPS_BAUD', 9600))
    simulate = os.environ.get('GPS_SIMULATE', '0') in ('1', 'true', 'yes')
    verbose = os.environ.get('GPS_VERBOSE', '1') in ('1', 'true', 'yes')
    sat_timeout = int(os.environ.get('GPS_SAT_TIMEOUT', 120))  # 120s (2 min) to acquire satellites
    fix_timeout = int(os.environ.get('GPS_FIX_TIMEOUT', 15))  # 15s to get fix
    max_attempts = int(os.environ.get('GPS_MAX_ATTEMPTS', 3))  # Try up to 3 times
    
    gps = GPSModule(port=port or '/dev/serial0', baudrate=baud, simulate=simulate, 
                    sat_acquire_timeout=sat_timeout, fix_timeout=fix_timeout)
    
    if gps.connect():
        print("GPS connected successfully\n")
        try:
            if not simulate:
                print("=" * 70)
                print("ULTRA-AGGRESSIVE SATELLITE ACQUISITION MODE (120s timeout)")
                print("=" * 70)
                
                total_sat_count = 0
                for attempt in range(1, max_attempts + 1):
                    print(f"\n[Attempt {attempt}/{max_attempts}] Waiting for 4+ satellites...")
                    sat_result = gps.wait_for_satellites(min_sats=4, verbose=True)
                    
                    if sat_result:
                        total_sat_count = max(total_sat_count, sat_result.get('sat_count', 0))
                    
                    if sat_result and sat_result.get('acquired'):
                        print(f"\n✓ SUCCESS: Got {sat_result['sat_count']} satellites on attempt {attempt}")
                        break
                    elif attempt < max_attempts:
                        print(f"⏳ Not enough satellites yet. Retrying in 5 seconds...")
                        time.sleep(5)
                
                if not (sat_result and sat_result.get('acquired')):
                    print(f"\n⚠ Could not acquire 4 satellites after {max_attempts} attempts")
                    print(f"  Maximum satellites seen: {total_sat_count}")
                    print("\n📍 TROUBLESHOOTING:")
                    print("  1. Move antenna to completely open outdoor area (away from buildings)")
                    print("  2. Remove any obstacles above antenna (trees, wires, roof)")
                    print("  3. Wait another 2-3 minutes for cold start")
                    print("  4. Check GPS module power indicator light")
                    print("  5. Try a different antenna if available")
                    print("\n  Continuing with current signal...\n")
                else:
                    print("\nNow attempting to get coordinates...\n")
            
            print("=" * 70)
            print("MONITORING GPS COORDINATES")
            print("=" * 70 + "\n")
            
            iteration = 0
            no_fix_count = 0
            while True:
                iteration += 1
                if verbose:
                    # Show GPS status (satellites, fix quality, etc)
                    status = gps.read_gps_status(timeout=5)
                    print(f"[{iteration}] {status['status_msg']}")
                    
                    # Try to get coordinates
                    location = gps.get_current_location()
                    print(f"    Location: {location}")
                    
                    if "[GPS signal unavailable]" in location:
                        no_fix_count += 1
                    else:
                        no_fix_count = 0
                    
                    # Show hint if still waiting
                    if no_fix_count > 5:
                        print("    💡 Tip: Ensure antenna has clear 360° sky view")
                else:
                    location = gps.get_current_location()
                    print(f"Current location: {location}")
                
                time.sleep(3)
        except KeyboardInterrupt:
            print("\n\nStopping GPS test...")
        finally:
            gps.close()
    else:
        print("Failed to connect to GPS")

if __name__ == "__main__":
    test_gps()