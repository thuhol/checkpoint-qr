# Checkpoint QR → Loopia WordPress Setup Guide

Complete guide to export check-ins via SFTP and auto-import as WordPress posts.

## Architecture

```
Checkpoint QR ──(SFTP)──> Loopia Server (checkpoint_exports/) ──(PHP Importer)──> WordPress Posts
```

1. **Checkpoint QR** uploads CSV + HTML files to Loopia via SFTP
2. **WordPress Plugin** watches the folder and creates posts automatically

---

## Part 1: Setup WordPress Importer Plugin

### Step 1: Upload Plugin to Loopia

Via FTP/SFTP, upload the `loopia-wordpress-importer` folder to your WordPress plugins:

```
Upload: checkpoint-qr-importer.php
To: /public_html/wp-content/plugins/checkpoint-qr-importer.php
```

Or as a plugin folder:
```
Upload: loopia-wordpress-importer/
To: /public_html/wp-content/plugins/checkpoint-qr-importer/
```

### Step 2: Activate Plugin

1. Log in to WordPress Admin (`https://yourdomain.com/wp-admin`)
2. Go to **Plugins → Installed Plugins**
3. Find **"Checkpoint QR Importer"**
4. Click **Activate**

### Step 3: Configure Importer

1. Go to **Settings → Checkpoint QR Importer**
2. Configure:
   - ✅ **Enable Importer** — check it
   - **Export Folder Path** — `/public_html/checkpoint_exports` (or where you want files)
   - **Post Status** — `Draft` (review before publishing) or `Publish` (live immediately)
   - ✅ **Auto Import (wp-cron)** — checks hourly for new files
   - ✅ **Cleanup after Import** — deletes files after importing (prevents duplicates)

### Step 4: Create Export Folder

In your Loopia server (via FTP client or SSH):

```bash
mkdir -p /public_html/checkpoint_exports
```

Or in cPanel/File Manager:
- Create folder: `checkpoint_exports`
- Inside: `public_html/`

---

## Part 2: Setup Checkpoint QR SFTP Export

### Get Loopia FTP/SFTP Credentials

From Loopia Control Panel:
1. Go to **Websites** → Your Site
2. Find **FTP Accounts** or **FTP/SFTP Access**
3. Note:
   - **Server:** `ftp.yourdomain.com` or `yourdomain.com`
   - **Port:** `22` (SFTP) or `21` (FTP)
   - **Username:** your FTP username
   - **Password:** your FTP password

### Configure Checkpoint QR

1. Open Checkpoint QR Admin
2. Go to **Settings**
3. Configure **SFTP Export** section:
   - ✅ **Enable SFTP Export**
   - **Server:** `ftp.yourdomain.com` (or from Loopia panel)
   - **Port:** `22`
   - **Username:** your FTP username
   - **Password:** your FTP password
   - **Remote Path:** `/public_html/checkpoint_exports`

4. Click **💾 Save SFTP Settings**
5. Click **🔄 Restart Server**

---

## Part 3: Export & Verify

### From Checkpoint QR

1. Go to **Admin → Reports**
2. Apply filters (optional)
3. Click **📤 Export via SFTP**
4. You should see: *"Uploaded checkpoint_20260607_120000.csv + checkpoint_20260607_120000.html"*

### In WordPress

1. Go to **Settings → Checkpoint QR Importer**
2. Click **📥 Import Now** (or wait for hourly auto-import)
3. Check **Posts → All Posts** (or Drafts)
4. Your check-in report should appear!

---

## Troubleshooting

### SFTP Connection Failed

| Issue | Solution |
|-------|----------|
| "Connection refused" | Verify SFTP server and port with Loopia support |
| "Authentication failed" | Double-check FTP username/password |
| "Directory not found" | Create the export folder first on Loopia |

### WordPress Import Fails

| Issue | Solution |
|-------|----------|
| "Folder not found" | Check the folder path matches SFTP remote path |
| "No files found" | Verify SFTP upload succeeded first |
| wp-cron not working | Visit your site or use real cron: `wget -q -O - https://yourdomain.com/wp-cron.php?doing_wp_cron` |

### Loopia-Specific

- **SFTP vs FTP:** Loopia supports both. Use SFTP (port 22) for encryption
- **File paths:** Absolute paths start with `/`, relative from WordPress root
- **wp-cron:** May be disabled on some Loopia plans. If so, use manual "Import Now" button
- **SSL:** Required for Application Passwords (if using REST API instead of SFTP)

---

## What Gets Exported

Each export creates:
- **CSV file:** `checkpoint_YYYYMMDD_HHMMSS.csv`
- **HTML file:** `checkpoint_YYYYMMDD_HHMMSS.html`

Both contain a table with:
- User name
- Email
- Checkpoint name
- Check-in time

The WordPress plugin:
- Creates a post titled "Checkpoint Report - YYYYMMDD_HHMMSS"
- Embeds the formatted table
- Adds metadata (source file, import time, check-in count)
- Optionally deletes the files after import

---

## Alternative: REST API Only

If SFTP is not available, use only the **WordPress REST API** method:
1. Enable WordPress Export in Settings
2. Get Application Password from WP Admin
3. Use "📝 Export to WordPress" button

This skips the file upload step and posts directly to WordPress.
