#!/usr/bin/env python3
"""
sys-backup-validator: Validate system backups with checksum verification
and integrity checks.
"""

import argparse
import hashlib
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def compute_checksum(filepath, algorithm="sha256", chunk_size=8192):
    """Compute the checksum of a file using the specified algorithm."""
    if algorithm == "sha256":
        hasher = hashlib.sha256()
    elif algorithm == "md5":
        hasher = hashlib.md5()
    elif algorithm == "sha1":
        hasher = hashlib.sha1()
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")

    with open(filepath, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def load_manifest(manifest_path):
    """Load a JSON manifest file describing backup contents and checksums."""
    with open(manifest_path, "r") as fh:
        manifest = json.load(fh)
    if "files" not in manifest:
        raise ValueError("Manifest must contain a 'files' key with file entries")
    logger.info("Loaded manifest from %s with %d file entries", manifest_path, len(manifest["files"]))
    return manifest


def generate_manifest(backup_dir, output_path, algorithm="sha256"):
    """Scan a backup directory and generate a manifest with checksums."""
    backup_path = Path(backup_dir)
    if not backup_path.is_dir():
        logger.error("Backup directory does not exist: %s", backup_dir)
        return False

    manifest = {
        "created_at": datetime.utcnow().isoformat(),
        "backup_dir": str(backup_path.resolve()),
        "algorithm": algorithm,
        "files": {},
    }

    file_count = 0
    for item in backup_path.rglob("*"):
        if item.is_file():
            rel_path = str(item.relative_to(backup_path))
            file_size = item.stat().st_size
            checksum = compute_checksum(str(item), algorithm)
            manifest["files"][rel_path] = {
                "checksum": checksum,
                "size": file_size,
                "modified": datetime.fromtimestamp(item.stat().st_mtime).isoformat(),
            }
            file_count += 1

    with open(output_path, "w") as fh:
        json.dump(manifest, fh, indent=2)

    logger.info("Generated manifest for %d files at %s", file_count, output_path)
    return True


def verify_backup(backup_dir, manifest_path, algorithm=None):
    """Verify backup files against a manifest, checking checksums and sizes."""
    manifest = load_manifest(manifest_path)
    backup_path = Path(backup_dir)

    if not backup_path.is_dir():
        logger.error("Backup directory does not exist: %s", backup_dir)
        return {"valid": False, "errors": ["Backup directory missing"], "summary": {}}

    algo = algorithm or manifest.get("algorithm", "sha256")
    errors = []
    warnings = []
    verified = 0
    failed = 0

    for rel_path, info in manifest["files"].items():
        file_path = backup_path / rel_path
        if not file_path.exists():
            errors.append(f"MISSING: {rel_path}")
            failed += 1
            continue

        actual_checksum = compute_checksum(str(file_path), algo)
        expected_checksum = info["checksum"]

        if actual_checksum != expected_checksum:
            errors.append(f"CORRUPTED: {rel_path} (expected {expected_checksum[:16]}..., got {actual_checksum[:16]}...)")
            failed += 1
        else:
            actual_size = file_path.stat().st_size
            expected_size = info.get("size")
            if expected_size is not None and actual_size != expected_size:
                errors.append(f"SIZE_MISMATCH: {rel_path} (expected {expected_size}, got {actual_size})")
                failed += 1
            else:
                verified += 1

    for root, dirs, files in os.walk(str(backup_path)):
        for fname in files:
            full_path = Path(root) / fname
            rel = str(full_path.relative_to(backup_path))
            if rel not in manifest["files"]:
                warnings.append(f"EXTRA_FILE: {rel}")

    total = len(manifest["files"])
    summary = {
        "total_expected": total,
        "verified_ok": verified,
        "failed": failed,
        "missing": len([e for e in errors if e.startswith("MISSING")]),
        "corrupted": len([e for e in errors if e.startswith("CORRUPTED")]),
        "size_mismatches": len([e for e in errors if e.startswith("SIZE_MISMATCH")]),
        "extra_files": len([w for w in warnings if w.startswith("EXTRA_FILE")]),
    }

    return {"valid": failed == 0, "errors": errors, "warnings": warnings, "summary": summary}


def check_integrity(backup_dir):
    """Perform additional integrity checks on backup directory structure."""
    backup_path = Path(backup_dir)
    issues = []

    if not backup_path.exists():
        return {"integrity": False, "issues": ["Backup root directory does not exist"]}

    total_size = 0
    file_count = 0
    dir_count = 0
    empty_dirs = []

    for item in backup_path.rglob("*"):
        if item.is_file():
            file_count += 1
            total_size += item.stat().st_size
            if item.stat().st_size == 0:
                issues.append(f"EMPTY_FILE: {item.relative_to(backup_path)}")
        elif item.is_dir():
            dir_count += 1
            contents = list(item.iterdir())
            if not contents:
                empty_dirs.append(str(item.relative_to(backup_path)))

    readable = os.access(str(backup_path), os.R_OK)
    if not readable:
        issues.append("BACKUP_DIR_NOT_READABLE")

    result = {
        "integrity": len([i for i in issues if not i.startswith("EMPTY_FILE")]) == 0,
        "issues": issues,
        "stats": {
            "total_size_bytes": total_size,
            "total_size_human": _format_bytes(total_size),
            "file_count": file_count,
            "directory_count": dir_count,
            "empty_directories": empty_dirs,
        },
    }
    return result


def _format_bytes(num_bytes):
    """Format byte count into human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.2f} PB"


def print_report(verify_result, integrity_result):
    """Print a formatted validation report to stdout."""
    print("=" * 60)
    print("  BACKUP VALIDATION REPORT")
    print("=" * 60)

    summary = verify_result.get("summary", {})
    print(f"\nChecksum Verification:")
    print(f"  Expected files : {summary.get('total_expected', 0)}")
    print(f"  Verified OK    : {summary.get('verified_ok', 0)}")
    print(f"  Missing        : {summary.get('missing', 0)}")
    print(f"  Corrupted      : {summary.get('corrupted', 0)}")
    print(f"  Size mismatch  : {summary.get('size_mismatches', 0)}")
    print(f"  Extra files    : {summary.get('extra_files', 0)}")

    stats = integrity_result.get("stats", {})
    print(f"\nIntegrity Check:")
    print(f"  Total size     : {stats.get('total_size_human', 'N/A')}")
    print(f"  Files          : {stats.get('file_count', 0)}")
    print(f"  Directories    : {stats.get('directory_count', 0)}")
    empty = stats.get("empty_directories", [])
    if empty:
        print(f"  Empty dirs     : {', '.join(empty)}")

    if verify_result["errors"]:
        print(f"\nErrors:")
        for err in verify_result["errors"]:
            print(f"  - {err}")

    if verify_result["warnings"]:
        print(f"\nWarnings:")
        for warn in verify_result["warnings"]:
            print(f"  - {warn}")

    if integrity_result["issues"]:
        print(f"\nIntegrity Issues:")
        for issue in integrity_result["issues"]:
            print(f"  - {issue}")

    print("\n" + "=" * 60)
    overall = verify_result["valid"] and integrity_result["integrity"]
    status = "PASSED" if overall else "FAILED"
    print(f"  RESULT: {status}")
    print("=" * 60)
    return overall


def main():
    """CLI entry point for sys-backup-validator."""
    parser = argparse.ArgumentParser(
        description="Validate system backups with checksum verification and integrity checks."
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    gen_parser = subparsers.add_parser("generate", help="Generate a backup manifest")
    gen_parser.add_argument("backup_dir", help="Path to the backup directory")
    gen_parser.add_argument("-o", "--output", default="backup-manifest.json", help="Output manifest path")
    gen_parser.add_argument("-a", "--algorithm", default="sha256", choices=["sha256", "md5", "sha1"], help="Hash algorithm")

    verify_parser = subparsers.add_parser("verify", help="Verify backup against manifest")
    verify_parser.add_argument("backup_dir", help="Path to the backup directory")
    verify_parser.add_argument("-m", "--manifest", default="backup-manifest.json", help="Manifest file path")
    verify_parser.add_argument("-a", "--algorithm", default=None, choices=["sha256", "md5", "sha1"], help="Hash algorithm override")
    verify_parser.add_argument("--report", action="store_true", help="Print detailed report")

    integrity_parser = subparsers.add_parser("integrity", help="Check backup directory integrity")
    integrity_parser.add_argument("backup_dir", help="Path to the backup directory")
    integrity_parser.add_argument("--report", action="store_true", help="Print detailed report")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    if args.command == "generate":
        success = generate_manifest(args.backup_dir, args.output, args.algorithm)
        sys.exit(0 if success else 1)

    elif args.command == "verify":
        result = verify_backup(args.backup_dir, args.manifest, args.algorithm)
        integrity = check_integrity(args.backup_dir)
        if args.report:
            ok = print_report(result, integrity)
        else:
            ok = result["valid"]
            print(json.dumps(result, indent=2))
        sys.exit(0 if ok else 1)

    elif args.command == "integrity":
        result = check_integrity(args.backup_dir)
        if args.report:
            empty_report = {"valid": result["integrity"], "errors": [], "warnings": result["issues"], "summary": {}}
            ok = print_report(empty_report, result)
        else:
            ok = result["integrity"]
            print(json.dumps(result, indent=2))
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
