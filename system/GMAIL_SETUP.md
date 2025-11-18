# Gmail Authentication & Email Verification Setup Guide

## Overview
This application now includes Gmail-based email verification using One-Time Passwords (OTP) during user signup. All new accounts must verify their email address before they can log in.

## Features Implemented

### 1. **Email Verification on Signup**
- Users provide username, email, and password during signup
- A 6-digit OTP is automatically generated and sent to their email
- Users must enter the OTP to complete registration
- Invalid OTP entries are limited to 3 attempts
- OTP codes expire after 5 minutes
- Users can request a new OTP if needed

### 2. **Gmail SMTP Integration**
- Uses Gmail's SMTP server (smtp.gmail.com:587)
- Secure TLS connection for email transmission
- Formatted HTML emails with clear verification instructions
- Professional email template with branding

### 3. **Database Schema**
Updated users table now includes:
- `email` TEXT UNIQUE - User's email address
- `is_verified` INTEGER DEFAULT 0 - Email verification status (0 = unverified, 1 = verified)

### 4. **Routes Added**
- `/verify-email` - GET: Display OTP entry form, POST: Verify OTP and create account
- `/resend-otp` - POST: Send new OTP code to user's email

---

## Gmail Setup Instructions

### Step 1: Enable 2-Step Verification
1. Go to [Google Account](https://myaccount.google.com/)
2. Click **Security** in the left menu
3. Scroll to "2-Step Verification" and click **Enable**
4. Follow Google's verification process

### Step 2: Generate Gmail App Password
1. Return to [Google Account Security](https://myaccount.google.com/security)
2. Scroll down to **App passwords** (only visible if 2-Step Verification is enabled)
3. Select:
   - **App**: Mail
   - **Device**: Windows Computer (or your device type)
4. Google will generate a **16-character password**
5. **Copy this password** (remove spaces)

### Step 3: Configure Environment Variables
1. Navigate to your webapp system directory:
   ```bash
   cd /home/pi/Webapp/system
   ```

2. Create `.env` file from the template:
   ```bash
   cp .env.example .env
   ```

3. Edit `.env` with your credentials:
   ```bash
   nano .env
   ```

4. Update the following variables:
   ```env
   MAIL_USERNAME=your-email@gmail.com
   MAIL_PASSWORD=xxxx xxxx xxxx xxxx  # 16-char app password (spaces can be included)
   FLASK_SECRET_KEY=<generate-random-key>
   ```

5. To generate a secure FLASK_SECRET_KEY:
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

6. Save and close the file (Ctrl+O, Enter, Ctrl+X in nano)

### Step 4: Verify Configuration
1. Check that `requirements.txt` includes Flask-Mail:
   ```bash
   grep -i "flask-mail" requirements.txt
   ```

2. Install/update requirements if needed:
   ```bash
   pip install -r requirements.txt
   ```

---

## Testing the Email Verification

### Test Signup Flow
1. Start the Flask application:
   ```bash
   python loginPage.py
   ```

2. Navigate to the signup page:
   ```
   http://localhost:5000/signup
   ```

3. Fill in:
   - Username: `testuser`
   - Email: `your-email@gmail.com` (must be a real email you have access to)
   - Password: `testpass123`
   - Confirm Password: `testpass123`

4. Click "SIGN UP"

5. Check your email inbox for the verification code

6. Enter the 6-digit OTP code and click "VERIFY & CREATE ACCOUNT"

7. You should see success message and can now login with your credentials

### Troubleshooting

**Problem**: "Could not send verification email"
- **Solution**: 
  - Verify `.env` file exists in `/home/pi/Webapp/system/`
  - Check that `MAIL_USERNAME` and `MAIL_PASSWORD` are correct
  - Ensure 2-Step Verification is enabled on Gmail account
  - Use Gmail App Password (not regular password)
  - Check internet connection

**Problem**: "Email already registered"
- **Solution**: Use a different email address or reset the database

**Problem**: "OTP expired" or "Invalid OTP"
- **Solution**: 
  - OTP codes expire after 5 minutes
  - Click "Resend Code" to request a new OTP
  - You have 3 attempts before lockout (try the "Resend Code" to reset)

**Problem**: Flask app won't start
- **Solution**:
  - Check Python syntax: `python -m py_compile loginPage.py`
  - Verify all imports are available: `pip install -r requirements.txt`
  - Check for port conflicts (default is 5000)

---

## Database Migration

If you have an existing database with users created before this update:

1. The application automatically adds the missing columns:
   - `email` (for new users)
   - `is_verified` (default 1 for existing users, so they can login)

2. Existing users can login normally but won't have emails associated with their accounts

3. To update old user records with emails (optional):
   ```sql
   UPDATE users SET is_verified = 1 WHERE is_verified IS NULL;
   ```

---

## Security Notes

1. **Never commit `.env` file to version control** - it contains sensitive credentials
2. **Gmail App Password is NOT your regular Gmail password**
3. **Disable App Password after app deployment** if no longer needed
4. **Use environment variables** - never hardcode credentials in the code
5. **FLASK_SECRET_KEY should be random and long** - critical for session security
6. **OTP is only stored in memory** - for production, consider using Redis or database persistence

---

## Production Considerations

### Future Enhancements
- Store OTP in database instead of memory (survives app restarts)
- Add rate limiting to prevent brute-force OTP attempts
- Implement 2FA (Two-Factor Authentication) on login
- Add email templates with company branding
- Implement password reset via email
- Add option to change registered email address

### Scaling
- For high-volume deployments, consider:
  - Using a transactional email service (SendGrid, Mailgun, etc.)
  - Caching OTP in Redis for better performance
  - Database-backed session storage
  - Email queue system for async sending

---

## File Changes Summary

### Modified Files
- `/home/pi/Webapp/system/loginPage.py` - Added email config, OTP functions, updated routes
- `/home/pi/Webapp/system/templates/signup.html` - Added email field and password confirmation
- `/home/pi/Webapp/system/requirements.txt` - Added Flask-Mail, python-dotenv

### New Files
- `/home/pi/Webapp/system/templates/verify_email.html` - OTP verification form
- `/home/pi/Webapp/system/.env.example` - Configuration template

---

## Quick Reference

| Component | Details |
|-----------|---------|
| OTP Length | 6 digits |
| OTP Expiry | 5 minutes (300 seconds) |
| Max Attempts | 3 before lockout |
| Resend Delay | 30 seconds |
| SMTP Server | smtp.gmail.com |
| SMTP Port | 587 (TLS) |
| Database Column | `is_verified` (0=unverified, 1=verified) |

---

## Support

For issues or questions:
1. Check logs in terminal for Flask errors
2. Verify `.env` file is in correct location
3. Test Gmail credentials manually if needed
4. Clear browser cache and try again
5. Check email spam/junk folder for verification codes

---

**Last Updated**: 2024
**Status**: Production Ready
