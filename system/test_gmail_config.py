#!/usr/bin/env python3
"""
Email Configuration Test Script
Tests Gmail SMTP connection and email sending capability
"""

import os
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def test_env_variables():
    """Check if required environment variables are set"""
    print("=" * 60)
    print("STEP 1: Checking Environment Variables")
    print("=" * 60)
    
    required_vars = ['MAIL_USERNAME', 'MAIL_PASSWORD']
    optional_vars = ['FLASK_SECRET_KEY', 'MAIL_SERVER', 'MAIL_PORT']
    
    all_good = True
    
    for var in required_vars:
        value = os.environ.get(var)
        if value:
            if var == 'MAIL_PASSWORD':
                print(f"✓ {var}: {'*' * len(value)} (hidden)")
            else:
                print(f"✓ {var}: {value}")
        else:
            print(f"✗ {var}: NOT SET (REQUIRED)")
            all_good = False
    
    for var in optional_vars:
        value = os.environ.get(var)
        if value:
            print(f"✓ {var}: {value}")
        else:
            print(f"- {var}: not set (using default)")
    
    return all_good

def test_flask_imports():
    """Test if required packages are installed"""
    print("\n" + "=" * 60)
    print("STEP 2: Checking Python Packages")
    print("=" * 60)
    
    packages = [
        ('flask', 'Flask'),
        ('flask_mail', 'Flask-Mail'),
        ('dotenv', 'python-dotenv'),
    ]
    
    all_good = True
    for package, display_name in packages:
        try:
            __import__(package)
            print(f"✓ {display_name}: installed")
        except ImportError:
            print(f"✗ {display_name}: NOT installed")
            all_good = False
    
    return all_good

def test_smtp_connection():
    """Test SMTP connection to Gmail"""
    print("\n" + "=" * 60)
    print("STEP 3: Testing Gmail SMTP Connection")
    print("=" * 60)
    
    username = os.environ.get('MAIL_USERNAME')
    password = os.environ.get('MAIL_PASSWORD')
    
    if not username or not password:
        print("✗ Cannot test: Email credentials not configured")
        print("  Please set MAIL_USERNAME and MAIL_PASSWORD in .env file")
        return False
    
    try:
        import smtplib
        print(f"Connecting to smtp.gmail.com:587...")
        print(f"Username: {username}")
        
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=10)
        print("✓ Connected to SMTP server")
        
        server.starttls()
        print("✓ TLS connection established")
        
        server.login(username, password)
        print("✓ Authentication successful!")
        
        server.quit()
        return True
        
    except smtplib.SMTPAuthenticationError as e:
        print(f"✗ Authentication failed: {e}")
        print("  Check that:")
        print("  - MAIL_USERNAME is your Gmail email address")
        print("  - MAIL_PASSWORD is your Gmail App Password (NOT regular password)")
        print("  - 2-Step Verification is enabled on Gmail account")
        return False
    except smtplib.SMTPException as e:
        print(f"✗ SMTP error: {e}")
        return False
    except Exception as e:
        print(f"✗ Connection error: {e}")
        print("  Check your internet connection and firewall settings")
        return False

def test_send_email():
    """Send a test email"""
    print("\n" + "=" * 60)
    print("STEP 4: Sending Test Email")
    print("=" * 60)
    
    username = os.environ.get('MAIL_USERNAME')
    
    if not username:
        print("✗ Cannot test: Email not configured")
        return False
    
    test_to = input(f"\nEnter recipient email address (or press Enter to use {username}): ").strip()
    if not test_to:
        test_to = username
    
    try:
        from flask import Flask
        from flask_mail import Mail, Message
        
        app = Flask(__name__)
        app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
        app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
        app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', True)
        app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
        app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
        app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER', 'noreply@birddetection.com')
        
        mail = Mail(app)
        
        msg = Message(
            subject='Email Configuration Test - OTP: 123456',
            recipients=[test_to],
            html="""
            <html>
                <body style="font-family: Arial, sans-serif; background-color: #f5f5f5;">
                    <div style="max-width: 600px; margin: 0 auto; padding: 20px; background-color: white; border-radius: 10px;">
                        <h2 style="color: #667eea;">Email Configuration Test</h2>
                        <p>This is a test email to verify that your Gmail SMTP configuration is working correctly.</p>
                        <div style="background-color: #f0f0f0; padding: 15px; border-radius: 5px; margin: 20px 0; text-align: center;">
                            <p style="font-size: 12px; color: #666; margin: 0 0 10px 0;">Your Test Code:</p>
                            <p style="font-size: 32px; letter-spacing: 5px; color: #667eea; margin: 0; font-weight: bold;">123456</p>
                        </div>
                        <p>If you received this email, your authentication system is ready to send OTP codes!</p>
                        <hr style="border: none; border-top: 1px solid #ddd; margin: 20px 0;">
                        <p style="font-size: 12px; color: #999; margin: 0;">This is an automated message from Bird Detection System.</p>
                    </div>
                </body>
            </html>
            """
        )
        
        with app.app_context():
            mail.send(msg)
        
        print(f"✓ Test email sent successfully to {test_to}")
        print("  Check your inbox for the test email!")
        return True
        
    except Exception as e:
        print(f"✗ Failed to send email: {e}")
        return False

def main():
    """Run all tests"""
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 58 + "║")
    print("║" + "  Gmail SMTP Configuration Test".center(58) + "║")
    print("║" + " " * 58 + "║")
    print("╚" + "=" * 58 + "╝")
    
    results = []
    
    # Test 1: Environment variables
    results.append(("Environment Variables", test_env_variables()))
    
    # Test 2: Imports
    results.append(("Python Packages", test_flask_imports()))
    
    # Test 3: SMTP Connection
    if results[0][1] and results[1][1]:
        results.append(("SMTP Connection", test_smtp_connection()))
    else:
        print("\nSkipping SMTP test (dependencies not ready)")
        results.append(("SMTP Connection", False))
    
    # Test 4: Send Email (optional)
    if results[2][1]:
        try:
            send_test = input("\nDo you want to send a test email? (y/N): ").strip().lower() == 'y'
            if send_test:
                results.append(("Send Test Email", test_send_email()))
        except KeyboardInterrupt:
            print("\nTest cancelled by user")
    
    # Summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    
    for test_name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{test_name:.<40} {status}")
    
    all_passed = all(result for _, result in results)
    
    print("=" * 60)
    if all_passed:
        print("\n✓ All tests passed! Your Gmail configuration is ready.")
        print("  You can now proceed with testing the signup flow.")
        return 0
    else:
        print("\n✗ Some tests failed. Please check the errors above.")
        print("  Review the GMAIL_SETUP.md guide for troubleshooting.")
        return 1

if __name__ == '__main__':
    sys.exit(main())
