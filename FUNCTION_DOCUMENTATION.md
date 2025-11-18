# Delete and Restore Functions Documentation

## Overview
Your Flask application already has fully implemented Delete and Restore functionality for archived images. These functions are located in `/home/pi/Webapp/system/loginPage.py`.

## Functions

### 1. **Restore Image Function**
- **Route**: `/api/restore-image` (POST)
- **Location**: `loginPage.py`, lines 1191-1247
- **Purpose**: Restore an archived image from `/home/pi/Webapp/system/static/Archived/` back to `/home/pi/Webapp/system/static/uploads/<species>/`

**Parameters (JSON)**:
```json
{
  "species": "Species_Name",
  "filename": "image_filename.jpg"
}
```

**What it does**:
1. Takes a JSON request with `species` and `filename`
2. Sanitizes the species name (alphanumeric, underscore, hyphen only)
3. Checks multiple possible archive paths (handles different archive formats):
   - `/Archived/<filename>` (flat archive)
   - `/Archived/<safe_name>_<filename>` (prefixed filename)
   - `/Archived/<safe_name>/<filename>` (legacy subfolder structure)
4. Moves the file from Archive to the appropriate species folder in uploads
5. Returns success/error status

**Response**:
```json
{
  "success": true,
  "restored": "restored_filename.jpg"
}
```

---

### 2. **Delete Archived Image Function (Permanent)**
- **Route**: `/api/delete-archived-image` (POST)
- **Location**: `loginPage.py`, lines 1249-1284
- **Purpose**: Permanently delete an archived image from `/home/pi/Webapp/system/static/Archived/`

**Parameters (JSON)**:
```json
{
  "species": "Species_Name",
  "filename": "image_filename.jpg"
}
```

**What it does**:
1. Takes a JSON request with `species` and `filename`
2. Sanitizes the species name
3. Checks multiple possible archive paths (same as restore function)
4. **Permanently deletes the file** using `os.remove()`
5. Returns success/error status

**Response**:
```json
{
  "success": true,
  "deleted": "deleted_filename.jpg"
}
```

---

## Frontend Integration

Your `Archive.html` file already has the frontend buttons and JavaScript handlers set up:

### Restore Button
- **Selector**: `.js-restore`
- **Handler**: `restoreImage(species, filename)` (lines ~1289)
- **Flow**: Shows confirmation → Calls `/api/restore-image` → Reloads page on success

### Delete Button
- **Selector**: `.js-delete`
- **Handler**: `deleteArchivedImage(species, filename)` (lines ~1311)
- **Flow**: Shows warning confirmation → Calls `/api/delete-archived-image` → Updates UI and reloads if empty

---

## File Structure

### Paths Used:
- **Archive Directory**: `/home/pi/Webapp/system/static/Archived/`
- **Upload Directory**: `/home/pi/Webapp/system/static/uploads/`
- **Upload Subdirectories**: `/home/pi/Webapp/system/static/uploads/<species_name>/`

### Archive Directory Can Contain:
1. **Flat structure** (default): `/Archived/filename.jpg`
2. **Prefixed flat**: `/Archived/Species_Name_filename.jpg`
3. **Subfolder structure** (legacy): `/Archived/Species_Name/filename.jpg`

All three formats are supported automatically by the restore and delete functions.

---

## Security Features

✅ **Login Required**: Both endpoints use `@login_required` decorator
✅ **Input Sanitization**: Species names are sanitized (alphanumeric, underscore, hyphen only)
✅ **Path Validation**: Only operates within designated directories
✅ **Error Handling**: Comprehensive try-catch with user-friendly error messages

---

## How to Use

### From Archive.html Interface:
1. User clicks **Restore** button → Image moves back to main uploads folder
2. User clicks **Delete** button → Image is permanently deleted with confirmation

### Programmatically:
```javascript
// Restore an image
fetch('/api/restore-image', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ 
    species: 'Red_Bird', 
    filename: 'capture_001.jpg' 
  })
})
.then(r => r.json())
.then(j => console.log(j.success ? 'Restored!' : 'Failed'));

// Delete an archived image
fetch('/api/delete-archived-image', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ 
    species: 'Red_Bird', 
    filename: 'capture_001.jpg' 
  })
})
.then(r => r.json())
.then(j => console.log(j.success ? 'Deleted!' : 'Failed'));
```

---

## Configuration

The functions are designed to work with the directory structure already in place:
- Archive files are stored in `/home/pi/Webapp/system/static/Archived/`
- Restored files go to `/home/pi/Webapp/system/static/uploads/<species>/`
- All path management is automatic and handles multiple archive formats

No additional configuration needed! ✨
