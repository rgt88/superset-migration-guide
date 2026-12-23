# Memindahkan Apache Superset 6.1.0 ke VM baru (Docker Compose, nginx, login hybrid)

Panduan langkah demi langkah dari pengalaman memindahkan Apache Superset 6.1.0 ke VM Rocky Linux 10.2 yang **tidak punya akses internet**. Semua nilai spesifik (IP, domain, nama pengguna, kata sandi, nama organisasi) sudah diganti placeholder berbentuk `<SEPERTI_INI>`.

> Status pembuktian: hal yang sudah diuji ditulis apa adanya. Hal yang belum dibuktikan ditandai **BELUM TERBUKTI**. Sesuaikan dengan lingkungan Anda dan uji sebelum dipakai di produksi.

## Isi repositori

```
.
├── README.md
├── .env.example
├── .gitignore
├── docker/Dockerfile.example
├── compose/docker-compose.example.yml
├── config/superset_config.example.py
├── nginx/superset.example.conf
├── scripts/check-cert.sh
└── docs/TROUBLESHOOTING.md
```

## Daftar isi

1. [Gambaran akhir](#1-gambaran-akhir)
2. [Prasyarat dan asumsi](#2-prasyarat-dan-asumsi)
3. [Siapkan VM](#3-siapkan-vm)
4. [Metadata: dump dan restore PostgreSQL](#4-metadata-dump-dan-restore-postgresql)
5. [Bangun image secara offline](#5-bangun-image-secara-offline)
6. [Docker Compose](#6-docker-compose)
7. [superset_config.py](#7-superset_configpy)
8. [Login hybrid (lokal dan LDAP)](#8-login-hybrid-lokal-dan-ldap)
9. [nginx dan sertifikat TLS](#9-nginx-dan-sertifikat-tls)
10. [Pemindaian kerentanan dan penambalan](#10-pemindaian-kerentanan-dan-penambalan)
11. [Pengguna, role, dan dashboard per divisi](#11-pengguna-role-dan-dashboard-per-divisi)
12. [Pengujian](#12-pengujian)
13. [Masalah yang ditemui dan solusinya](#13-masalah-yang-ditemui-dan-solusinya)
14. [Yang belum selesai](#14-yang-belum-selesai)
15. [Catatan keamanan](#15-catatan-keamanan)

---

## 1. Gambaran akhir

```
Pengguna --HTTPS 443--> nginx (host) --> 127.0.0.1:8088  Superset (container "superset")
                                                |
                      +-------------------------+-----------------------------+
                      |                         |                             |
                  Redis (cache,         PostgreSQL metadata            Sumber data (read-only)
                  antrean Celery)       (di host, 5432)                ClickHouse, Netezza, dll.
                                                |
                                        LDAP/AD (StartTLS) untuk login
Container lain: superset-worker (Celery), superset-beat (penjadwal), superset-init (sekali jalan)
```

Keputusan desain:

- **Versi sama dengan server lama** (Superset 6.1.0) dan **`SECRET_KEY` yang sama**, supaya kredensial koneksi data terenkripsi di metadata tetap terbaca.
- nginx berjalan **di host**, Superset hanya mendengarkan di `127.0.0.1`.
- Database metadata PostgreSQL berada di host (dikelola tim lain), bukan container.
- Tidak ada data bisnis di VM. Superset hanya membaca dari sumber data.

## 2. Prasyarat dan asumsi

- VM Rocky Linux 10.2, Docker dan plugin Compose terpasang.
- PostgreSQL 16 yang bisa dijangkau dari container (lewat `host.docker.internal`, atau IP gateway Docker).
- Server **tanpa internet**: semua paket Python, sumber, dan image dibawa dari laptop atau registry internal.
- Akses ke registry image internal `<REGISTRY>:5000` (untuk distribusi dan pemindaian).
- Laptop dengan internet untuk mengunduh paket (`pip download`).
- Jangan menaruh kata sandi atau `SECRET_KEY` langsung di perintah shell (terekam di riwayat dan log audit). Simpan di berkas `.env` dan isi lewat editor.

## 3. Siapkan VM

1. Izin dan SELinux. Biarkan SELinux `Enforcing`. nginx perlu boleh meneruskan ke proses lain:
   ```bash
   sudo setsebool -P httpd_can_network_connect 1
   ```
2. Firewall. Buka hanya yang perlu:
   ```bash
   sudo firewall-cmd --permanent --add-service=https
   sudo firewall-cmd --reload
   sudo firewall-cmd --list-all
   ```
   Port 80 hanya dibuka bila ingin pengalihan HTTP ke HTTPS (butuh persetujuan keamanan).
3. Folder kerja:
   ```bash
   sudo mkdir -p /opt/superset && sudo chown $USER /opt/superset
   ```
4. Isi `/opt/superset/.env` lewat editor (`nano`), **jangan** lewat `echo` di terminal:
   Contoh: [`.env.example`](.env.example).
   Lalu `chmod 600 /opt/superset/.env`.

## 4. Metadata: dump dan restore PostgreSQL

Di server lama, ambil dump format custom (jangan lupa menaruhnya di tempat yang hanya bisa dibaca Anda):

```bash
umask 077
pg_dump -h <HOST_LAMA> -U <USER_DB> -d <NAMA_DB> -Fc -f superset_meta.dump
```

Di server baru, buat database dan user kosong (oleh admin Postgres), lalu restore:

```bash
pg_restore -h 127.0.0.1 -U <USER_DB> -d <NAMA_DB> --no-owner --role=<USER_DB> superset_meta.dump
```

Pemeriksaan setelah restore (jumlah harus sama dengan server lama):

```sql
select count(*) from dashboards;
select count(*) from slices;
select count(*) from ab_user;
select count(*) from dbs;
```

Catatan:
- Karena `SECRET_KEY` sama, koneksi data di metadata tetap bisa didekripsi. Jika berbeda, semua kata sandi koneksi harus diisi ulang.
- Dump berisi data sensitif (hash kata sandi, URI koneksi). Hapus setelah selesai.
- Pastikan `pg_hba.conf` memakai autentikasi kata sandi yang kuat (`scram-sha-256`), bukan `trust`.

## 5. Bangun image secara offline

### 5.1 Strategi

Image dasar `apache/superset:6.1.0-py311` dibawa ke server (lewat registry internal atau `docker save`). Semua tambahan dibangun dari berkas lokal.

Di **laptop**, unduh paket untuk Linux Python 3.11. Gunakan **`--no-deps`** supaya pip tidak ikut menarik dependensi lain:

```bash
pip download --no-deps --only-binary=:all: \
  --platform manylinux2014_x86_64 --python-version 3.11 --implementation cp \
  -d wheelhouse2 pyarrow==23.0.1 paramiko==5.0.0 invoke==3.0.3
```

(Gunakan platform `manylinux_2_28_x86_64` untuk paket yang memerlukannya, misalnya pyarrow terbaru.) Untuk paket yang hanya berbentuk sumber (misalnya `python-ldap`), unduh `.tar.gz` ke folder `src/`.

Salin `wheelhouse*/` dan `src/` ke server (SFTP), pastikan **tidak ada wheel ganda** (`ls wheelhouse | sed 's/-[0-9].*//' | sort | uniq -d` harus kosong).

### 5.2 Dockerfile (dua tahap, satu layer akhir)

Berkas lengkap: [`docker/Dockerfile.example`](docker/Dockerfile.example). Ringkasan isinya: dua tahap (bangun lalu salin ke `FROM scratch` agar satu layer), tambal paket OS, pasang paket dari `wheelhouse` secara offline (`--no-deps --no-index`), pasang `python-ldap` dari sumber dengan `set -e`, buang pip/setuptools/wheel dan uv, lalu uji impor.

### 5.3 Membangun dan memverifikasi

```bash
cd /opt/superset
docker tag <IMAGE>:6.1.0 <IMAGE>:6.1.0-cadangan     # simpan yang sedang jalan
docker build -t <IMAGE>:6.1.0-baru .
docker image inspect <IMAGE>:6.1.0-baru --format '{{len .RootFS.Layers}}'   # harus 1
```

Keluaran build yang benar memuat: `PYARROW-PARAMIKO OK`, `LDAP OK`, `SLAPDTEST-BERSIH`, `PYTHON-SISTEM-BERSIH`, `PIP-VENV-BERSIH`, dan `import OK`. Jika tidak, **jangan lanjut**. Pastikan Dockerfile yang dibangun memang versi terbaru sebelum menyalahkan log (pernah build dijalankan dengan Dockerfile lama dan log lama tampak seperti baru).

Dorong ke registry untuk dipindai: `docker tag` ke `<REGISTRY>:5000/<IMAGE>:<LABEL>` lalu `docker push`.

## 6. Docker Compose

Contoh `/opt/superset/docker-compose.yml`. Bagian `volumes`, `extra_hosts`, `ports`, dan perintah `superset-init` adalah **contoh yang disusun ulang**, bukan salinan persis dari instalasi kami; yang disalin apa adanya hanya nama service, perintah Celery, dan healthcheck. Sesuaikan:

Berkas lengkap: [`compose/docker-compose.example.yml`](compose/docker-compose.example.yml) (service `superset`, `superset-worker`, `superset-beat`, `superset-init`, `redis`; healthcheck worker dan beat sudah disesuaikan).

Catatan: nama service `superset` (bukan `web`). Perintah restart: `docker compose restart superset`.

Menjalankan:

```bash
cd /opt/superset
docker compose config -q && echo "YAML VALID"
docker compose up -d
docker compose ps
```

## 7. superset_config.py

Contoh yang sudah disanitasi (nilai rahasia dibaca dari lingkungan):

Berkas lengkap: [`config/superset_config.example.py`](config/superset_config.example.py) (kunci rahasia dari lingkungan, kolam koneksi metadata, cache Redis, `DASHBOARD_RBAC`, LDAP StartTLS, role pendaftaran `PENDING`).

Pastikan kata sandi tidak ikut ke repositori: berkas `.env` masuk `.gitignore`.

## 8. Login hybrid (lokal dan LDAP)

Tujuan: satu halaman login dengan pilihan **Local Authentication** atau **LDAP**.

- `AUTH_TYPE = AUTH_DB` ditambah *security manager* kustom (`MultiAuthSecurityManager`) dan tampilan login kustom di `/app/pythonpath`. Pengguna memilih domain autentikasi di formulir, lalu manajer memilih jalur DB atau LDAP. Kode kustom itu tidak disertakan di sini; konsepnya mengikuti dokumentasi Flask-AppBuilder untuk `AuthView` dan `auth_user_ldap`.
- LDAP memakai **StartTLS wajib** dan sertifikat CA organisasi di `ldap-ca.crt`.
- Tidak memakai pemetaan grup AD ke role (`AUTH_ROLES_MAPPING` tidak diatur). Role diberikan manual.
- `AUTH_ROLES_SYNC_AT_LOGIN` tidak diatur (bawaan `False`), jadi role yang diberikan manual tidak tertimpa saat login berikutnya. Perilaku ini belum diuji langsung (**BELUM TERBUKTI**).

### Aktivasi manual akun AD baru

1. Buat role kosong `PENDING` (Settings, List Roles, tanpa izin apa pun) **sebelum** mengubah konfigurasi.
2. Ubah `AUTH_USER_REGISTRATION_ROLE = "PENDING"`, restart `superset`.
3. Akun AD yang login pertama kali terdaftar dengan role `PENDING` dan tidak melihat apa pun.
4. Admin memberi role yang benar lewat Settings, List Users.

Bahwa alur ini berjalan penuh untuk akun AD yang benar-benar baru **BELUM TERBUKTI**; uji dengan satu akun.

## 9. nginx dan sertifikat TLS

### 9.1 Pasang sertifikat

Siapkan tiga berkas dari penerbit: sertifikat server, CA bundle, dan kunci privat. Periksa dulu:

```bash
# nama host sesuai
openssl x509 -in server.crt -noout -subject -ext subjectAltName
# masa berlaku
openssl x509 -in server.crt -noout -dates
# kunci cocok dengan sertifikat (dua hash harus sama)
openssl x509 -in server.crt -noout -pubkey | openssl sha256
openssl pkey -in server.key -pubout | openssl sha256
# rantai valid
openssl verify -CAfile ca-bundle.crt server.crt
```

Buat fullchain (sertifikat server dulu, lalu CA) dan pasang:

```bash
cat server.crt ca-bundle.crt | sudo tee /etc/pki/tls/certs/<DOMAIN>-fullchain.crt >/dev/null
sudo install -m 600 -o root -g root server.key /etc/pki/tls/private/<DOMAIN>.key
sudo restorecon -v /etc/pki/tls/certs/<DOMAIN>-fullchain.crt /etc/pki/tls/private/<DOMAIN>.key
```

Setelah selesai, **hapus semua salinan kunci privat** di tempat lain (folder unggahan, laptop, pesan obrolan).

### 9.2 Konfigurasi nginx

Berkas lengkap: [`nginx/superset.example.conf`](nginx/superset.example.conf).

Terapkan dengan aman:

```bash
sudo cp -p /etc/nginx/conf.d/superset.conf /etc/nginx/conf.d/superset.conf.bak
sudo nginx -t && sudo systemctl reload nginx     # jika 'nginx -t' gagal, kembalikan cadangan
```

Buktikan sertifikat yang **sedang disajikan**:

```bash
echo | openssl s_client -connect 127.0.0.1:443 -servername <DOMAIN> 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates -fingerprint -sha256
```

Setelah `reload`, pemeriksaan pertama sempat menampilkan sertifikat lama, lalu yang baru. Beri jeda beberapa detik. Penyebabnya diduga jeda reload (**BELUM TERBUKTI**).

Setelah HTTPS benar: ubah `PUBLIC_URL`/alamat dasar di konfigurasi ke nama baru (perlu membuat ulang container), dan daftarkan sertifikat ke pemantauan keamanan (sidik jari, penerbit, tanggal kedaluwarsa).

## 10. Pemindaian kerentanan dan penambalan

Image diperiksa dengan Trivy (hanya temuan yang sudah ada perbaikannya). Hasil berurutan:

| Tahap | Hasil pindai (hanya temuan yang sudah ada perbaikannya) |
| --- | --- |
| Image bawaan, Python 3.10 | 3388 temuan: 16 Critical, 545 High |
| Image Python 3.11 + tambal OS/Python, satu layer | 3 temuan: 0 Critical, 1 High (pyarrow), 2 Low |
| Setelah pyarrow dan paramiko dinaikkan | 0 Critical, 0 High, 0 Medium, 1 Low (Flask) |

Hal yang membantu menurunkan temuan:

- Pakai image dasar Python 3.11 dan `apt-get upgrade`.
- Hapus `pip`, `setuptools`, `wheel` sistem dan dari venv (salinan lama sering terdeteksi).
- Hapus berkas contoh yang mirip rahasia (misalnya kunci contoh `slapdtest` milik python-ldap, dan contoh format service account di kode form sumber data). Trivy memindai rahasia **per layer**, jadi hapus di langkah yang sama ketika berkas dibuat, atau ratakan ke satu layer dengan `FROM scratch`.
- Paket yang diperbarui di luar rentang yang dideklarasikan Superset (pyarrow, cryptography, msgpack) harus didokumentasikan jujur sebagai pengecualian, dan diuji di jalur yang memakainya.

Pembatas versi Superset 6.1.0 yang dideklarasikan (periksa dengan `docker image inspect` atau metadata paket) tidak selalu sama dengan yang berjalan. Contoh yang terbukti: pyarrow 23.0.1 bersama numpy 1.26.4, pandas 2.1.4, dan SQLAlchemy 1.4.54 berjalan baik di server lama, walau deklarasi Superset menyebut pyarrow di bawah 19.

Alasan **tidak** menaikkan Flask ke 3.x: Flask 3 membutuhkan Flask-SQLAlchemy 3.0.x (versi 2.5.1 gagal dengan Flask 3, galat `_app_ctx_stack`), dan itu menyentuh lapisan database Superset. Diajukan sebagai pengecualian beralasan. Juga: pandas 2.2.x tidak cocok dengan SQLAlchemy 1.4 (`to_sql`/`read_sql` gagal), jadi pandas dipertahankan di 2.1.x.

## 11. Pengguna, role, dan dashboard per divisi

- **Pagar cabang (RLS)**: aturan Row Level Security terikat ke role. Role cabang dibatasi ke data cabangnya. Jangan memberi role cabang kepada pengguna divisi bila tidak ingin pembatasan itu berlaku.
- **Dashboard per divisi** memakai Dashboard RBAC (`DASHBOARD_RBAC: True`): di properti dashboard, bagian Access & ownership, isi role yang boleh melihat. Role lain tidak melihat dashboard itu.
- RLS menentukan **baris data** yang terlihat, sedangkan Dashboard RBAC menentukan **siapa boleh melihat dashboard**. Keduanya berbeda dan bekerja bersama.
- Dashboard RBAC hanya mengunci dashboard. Role lain yang punya akses ke dataset tetap bisa membuat chart sendiri dari dataset itu. Batasi juga izin dataset bila datanya sensitif.
- Apakah role divisi terkena filter RLS cabang bergantung pada apakah role itu tercantum di aturan RLS (**BELUM TERBUKTI** tanpa audit aturan).

Membersihkan akun lama dengan aman:

1. Cadangkan metadata (`pg_dump`).
2. Periksa semua tabel yang mengacu ke `ab_user` (kunci asing), hitung baris terkait, dan lihat aturan `on delete`:
   ```sql
   select con.conrelid::regclass, att.attname, con.confdeltype
   from pg_constraint con
   join pg_attribute att on att.attrelid = con.conrelid and att.attnum = any(con.conkey)
   where con.contype = 'f' and con.confrelid = 'ab_user'::regclass;
   ```
3. Hapus dalam satu transaksi dan batalkan otomatis bila hasilnya tidak sesuai.
4. Perhatikan dampaknya: kolom `user_id` di log dan riwayat query menjadi kosong (nama pelaku hilang). Jika perlu audit, simpan cadangannya.
5. Akun yang memiliki dashboard, chart, atau dataset sebaiknya tidak dihapus tanpa memindahkan kepemilikannya.

## 12. Pengujian

Setelah setiap perubahan besar (image, konfigurasi, sertifikat):

1. `docker compose ps`: `superset` dan `superset-worker` berstatus `healthy`.
2. Tes koneksi setiap sumber data (Settings, Database Connections, Test Connection).
3. Login lokal dan login LDAP dari browser.
4. Buka dashboard terberat; periksa jumlah dashboard, chart, dan pengguna sama dengan server lama.
5. SQL Lab (admin), unggah CSV/Excel, ekspor CSV/Excel dari chart.
6. HTTPS: sertifikat yang disajikan sama dengan berkas, TLS 1.2/1.3, tanpa peringatan di browser.
7. Uji beban bertahap (30 sampai 50 pengguna bersamaan) pada dashboard paling berat.

## 13. Masalah yang ditemui dan solusinya

Lihat [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md).

## 14. Yang belum selesai

- Pemasangan image terbaru ke Compose dan uji penuh di browser.
- Uji login AD untuk akun yang benar-benar baru (role `PENDING`).
- Audit aturan RLS terhadap role divisi.
- Backup harian otomatis dan uji restore (baru ada cadangan manual).
- Uji beban 30 sampai 50 pengguna.
- Laporan terjadwal dan Playwright: ditunda karena server tidak bisa mengirim email.
- Penyempurnaan CSS cetak (nama elemen masih tebakan) dan editor CSS yang macet.
- Pengalihan HTTP ke HTTPS (membuka port 80) dan menaikkan HSTS bertahap.
- Layanan systemd untuk PostgreSQL dan penggantian autentikasi `trust` ke `scram-sha-256` (oleh pengelola database).

## 15. Catatan keamanan

- Jangan menyimpan `.env`, `SECRET_KEY`, kata sandi, kunci privat, berkas dump, atau sertifikat di repositori publik.
- Sebelum mengunggah, cari kebocoran: IP, nama domain, nama pengguna, nama organisasi, dan alamat email di seluruh berkas (`git grep -nEi "..."`).
- Riwayat git menyimpan semuanya. Jika rahasia pernah ter-commit, anggap sudah bocor dan ganti nilainya, jangan hanya menghapus berkas.
- Pertimbangkan membatasi apa yang dipublikasikan tentang kelemahan lingkungan yang masih terbuka.
