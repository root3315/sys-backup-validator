# sys-backup-validator

Validate system backups with checksum verification and integrity checks.

## Features

- Generate backup manifests with file checksums (SHA-256, SHA-1, MD5)
- Verify backup files against a manifest to detect corruption or missing files
- Detect extra files not listed in the manifest
- Perform integrity checks on backup directory structure
- Human-readable reports and JSON output

## Installation

No external dependencies required. Uses Python 3.6+ standard library only.

## Usage

### Generate a manifest

Scan a backup directory and produce a JSON manifest with checksums:

```bash
python3 sys_backup_validator.py generate /path/to/backup -o manifest.json
```

Specify a different hash algorithm:

```bash
python3 sys_backup_validator.py generate /path/to/backup -a md5
```

### Verify a backup

Check all files in a backup directory against a manifest:

```bash
python3 sys_backup_validator.py verify /path/to/backup -m manifest.json --report
```

Override the hash algorithm used during verification:

```bash
python3 sys_backup_validator.py verify /path/to/backup -m manifest.json -a sha256
```

Output raw JSON results:

```bash
python3 sys_backup_validator.py verify /path/to/backup -m manifest.json
```

### Check integrity

Inspect backup directory structure for issues:

```bash
python3 sys_backup_validator.py integrity /path/to/backup --report
```

## Manifest Format

The generated manifest is a JSON file:

```json
{
  "created_at": "2026-04-14T10:30:00.000000",
  "backup_dir": "/path/to/backup",
  "algorithm": "sha256",
  "files": {
    "etc/passwd": {
      "checksum": "a1b2c3d4...",
      "size": 2048,
      "modified": "2026-04-14T09:00:00"
    }
  }
}
```

## Exit Codes

| Code | Meaning                        |
|------|--------------------------------|
| 0    | All checks passed              |
| 1    | Verification or check failed   |

## License

MIT
