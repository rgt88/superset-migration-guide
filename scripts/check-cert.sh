#!/bin/bash
# Memeriksa berkas sertifikat sebelum dipasang (hanya membaca).
# Pemakaian: ./check-cert.sh server.crt ca-bundle.crt server.key
set -eu
CRT="$1"; CA="$2"; KEY="$3"
echo "== Subjek dan SAN =="
openssl x509 -in "$CRT" -noout -subject -ext subjectAltName
echo "== Masa berlaku =="
openssl x509 -in "$CRT" -noout -dates
echo "== Kunci cocok dengan sertifikat (dua hash harus sama) =="
openssl x509 -in "$CRT" -noout -pubkey | openssl sha256
openssl pkey -in "$KEY" -pubout | openssl sha256
echo "== Rantai =="
openssl verify -CAfile "$CA" "$CRT"
