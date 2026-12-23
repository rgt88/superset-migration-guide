# Masalah yang ditemui dan solusinya

| Gejala | Penyebab | Solusi |
| --- | --- | --- |
| `ModuleNotFoundError: ldap` saat build | `python-ldap` perlu mengunduh sumber, server tanpa internet; rantai perintah dengan `;` menelan galat | Unduh `.tar.gz` ke folder `src/`, pasang dengan `--no-index`, dan pakai `set -e` |
| Galat versi NumPy saat memasang pyarrow | `pip download` menarik dependensi (diduga NumPy 2) | Unduh dengan `--no-deps` |
| Build memakai Dockerfile lama | Berkas di server tidak diperbarui, log lama terbaca | Periksa tanggal dan isi Dockerfile (`grep`) sebelum build |
| `superset-worker` dan `superset-beat` berstatus unhealthy | Healthcheck bawaan image memeriksa port 8088, yang tidak dipakai keduanya | Beri worker `celery inspect ping`, matikan healthcheck beat |
| `QueuePool limit of size 5 overflow 10 reached` di dashboard besar | Kolam koneksi metadata habis (jejak `bind.connect()`); dugaan kuat, bukan dari sumber data | Naikkan `max_overflow` dan `pool_timeout` di `SQLALCHEMY_ENGINE_OPTIONS`, dengan memperhitungkan `max_connections` Postgres. **Jangan** memberi parameter kolam di Engine Parameters sumber data (ditolak, Test Connection gagal) |
| Unduhan PDF dashboard jelek, halaman kosong | PDF bawaan dibuat di browser (jsPDF) berupa foto layar yang dipotong per halaman; chart yang belum tergambar jadi kosong | Cetak dari Chrome (A4 landscape, background graphics, tanpa header/footer) dengan CSS `@media print` |
| Tooltip chart meleset dari kursor | CSS `zoom` pada area dashboard | Jangan memakai `zoom`; besarkan tinggi komponen di mode edit |
| Teks terpotong dan scrollbar di dalam kotak dashboard | Tinggi kotak tetap, teks lebih panjang (juga terjadi di server lama) | Besarkan tinggi kotak di mode edit |
| Editor CSS di Edit properties berputar terus (`ChunkLoadError`) | Belum diketahui; berkas program yang diminta dilayani nginx dengan HTTP 200 | **Belum terselesaikan** |
| `sudo` meminta kata sandi di tengah perintah dan merusak keluaran | Prompt tertangkap pengalihan keluaran | Jalankan `sudo -v &&` di depan perintah |
| Perintah panjang memutus sesi terminal | Batas panjang di bastion/PAM | Kirim skrip sebagai berkas, bukan ditempel |

