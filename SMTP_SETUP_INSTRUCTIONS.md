# SMTP Configuration Instructions

## Quick Setup

1. **Copy the environment file:**
   ```bash
   copy .env.example .env
   ```

2. **Edit the `.env` file and replace the placeholder values:**
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=your-actual-email@gmail.com
   SMTP_PASS=your-app-password
   SMTP_FROM=your-actual-email@gmail.com
   ```

## Gmail Setup (Recommended)

### Step 1: Enable 2-Factor Authentication
1. Go to [Google Account Settings](https://myaccount.google.com/)
2. Click "Security" → "2-Step Verification"
3. Follow the setup process

### Step 2: Generate App Password
1. Go to [Google Account Settings](https://myaccount.google.com/)
2. Click "Security" → "App passwords"
3. Select "Mail" and "Other (Custom name)"
4. Enter "Historical Image Analyzer" as the name
5. Copy the 16-character password (e.g., `abcd efgh ijkl mnop`)

### Step 3: Update .env file
```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=youremail@gmail.com
SMTP_PASS=abcd efgh ijkl mnop
SMTP_FROM=youremail@gmail.com
```

## Other Email Providers

### Outlook/Hotmail
```
SMTP_HOST=smtp-mail.outlook.com
SMTP_PORT=587
SMTP_USER=youremail@outlook.com
SMTP_PASS=your-password
SMTP_FROM=youremail@outlook.com
```

### Yahoo Mail
```
SMTP_HOST=smtp.mail.yahoo.com
SMTP_PORT=587
SMTP_USER=youremail@yahoo.com
SMTP_PASS=your-app-password
SMTP_FROM=youremail@yahoo.com
```

## Testing

1. Restart your Flask application
2. Go to login page → "Forgot Password"
3. Enter an email address
4. You should receive an actual email instead of seeing the development modal

## Troubleshooting

- **"Authentication failed"**: Check your app password is correct
- **"Connection refused"**: Verify SMTP_HOST and SMTP_PORT
- **"Sender address rejected"**: Make sure SMTP_FROM matches SMTP_USER
- **Still seeing development modal**: Check that all SMTP fields are filled in your `.env` file

## Security Notes

- Never commit your `.env` file to version control
- Use app passwords, not your regular email password
- The `.env` file is already in `.gitignore` for security
