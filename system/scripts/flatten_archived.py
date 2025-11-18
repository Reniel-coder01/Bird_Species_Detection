#!/usr/bin/env python3
"""
Safely flatten the Archived folder:
- Moves image files from any subdirectories under ARCHIVE_DIR into ARCHIVE_DIR root.
- Avoids overwriting by prefixing the filename with the subdirectory name if needed.
- Removes empty subdirectories afterwards.
- Prints a summary of actions.

Use with caution. Run from project root or any location; script uses absolute path configured below.
"""
import os
import shutil
from pathlib import Path

ARCHIVE_DIR = Path('/home/pi/Webapp/system/static/Archived')
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tiff'}

if not ARCHIVE_DIR.exists():
    print(f"Archive dir not found: {ARCHIVE_DIR}")
    raise SystemExit(1)

moved = []
skipped = []
errors = []

# Iterate over immediate children of ARCHIVE_DIR
for entry in sorted(ARCHIVE_DIR.iterdir()):
    if entry.is_dir():
        folder_name = entry.name
        for item in sorted(entry.iterdir()):
            if item.is_file() and item.suffix.lower() in IMAGE_EXTS:
                target_name = item.name
                target_path = ARCHIVE_DIR / target_name
                # If target exists, prefix with folder name to avoid collision
                if target_path.exists():
                    # If already prefixed with folder name, try numeric suffix
                    pref = f"{folder_name}_" + item.name
                    target_path = ARCHIVE_DIR / pref
                    i = 1
                    while target_path.exists():
                        target_path = ARCHIVE_DIR / f"{folder_name}_{i}_{item.name}"
                        i += 1
                try:
                    shutil.move(str(item), str(target_path))
                    moved.append((str(item), str(target_path)))
                except Exception as e:
                    errors.append((str(item), str(e)))
            else:
                # Non-image files - skip (you can change behavior if you want)
                skipped.append(str(item))
        # After processing, try to remove the directory if empty
        try:
            if not any(entry.iterdir()):
                entry.rmdir()
                print(f"Removed empty folder: {entry}")
            else:
                print(f"Folder not empty, left in place: {entry}")
        except Exception as e:
            errors.append((str(entry), str(e)))
    else:
        # if it's a file already in root, leave it
        continue

print('\nSummary:')
print(f'Moved files: {len(moved)}')
for src, dst in moved[:50]:
    print(f'  {src} -> {dst}')
if len(moved) > 50:
    print(f'  ... and {len(moved)-50} more')
print(f'Skipped (non-image) items: {len(skipped)}')
if skipped:
    for s in skipped[:20]:
        print(f'  {s}')
    if len(skipped) > 20:
        print(f'  ... and {len(skipped)-20} more')
print(f'Errors: {len(errors)}')
for p, e in errors[:20]:
    print(f'  {p}: {e}')

print('\nDone.')
