#!/bin/bash
# Encrypted backup of local secrets so a new laptop can restore them from the private GitHub repo.
#   scripts/secrets_backup.sh backup    -> asks YOU for a passphrase, writes secrets/secrets-backup.enc
#   scripts/secrets_backup.sh restore   -> asks for the passphrase, restores .env, .secrets/, ~/Backups/app-local-secrets
# Only the encrypted file is committed. The passphrase never touches disk, logs or chat:
# keep it in a password manager (e.g. iCloud Keychain / Google Password Manager).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=secrets/secrets-backup.enc
case "${1:-}" in
  backup)
    mkdir -p secrets
    TMP=$(mktemp -t gs-secrets).tar.gz
    tar -czf "$TMP" -C "$PWD" .env .secrets -C "$HOME" Backups/app-local-secrets 2>/dev/null || tar -czf "$TMP" -C "$PWD" .env .secrets
    echo "Choose a strong passphrase (you'll be asked twice). Save it in your password manager."
    openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -in "$TMP" -out "$OUT"
    rm -f "$TMP"
    echo "Wrote $OUT ($(wc -c < "$OUT") bytes, encrypted). Commit it: git add $OUT && git commit -m 'Encrypted secrets backup' && git push"
    ;;
  restore)
    [ -f "$OUT" ] || { echo "$OUT not found"; exit 1; }
    TMP=$(mktemp -t gs-secrets).tar.gz
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in "$OUT" -out "$TMP"
    tar -xzf "$TMP" -C "$PWD" .env .secrets 2>/dev/null || true
    mkdir -p "$HOME/Backups" && tar -xzf "$TMP" -C "$HOME" Backups/app-local-secrets 2>/dev/null || true
    rm -f "$TMP"; chmod 600 .env
    echo "Restored .env, .secrets/ and ~/Backups/app-local-secrets (if present in the backup)."
    ;;
  *) echo "usage: $0 backup|restore"; exit 2 ;;
esac
