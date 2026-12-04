# PSIKOTES PRO — MVP Cloud-ready

Website persiapan POLRI dan CPNS. Versi ini mempertahankan MVP sebelumnya dan menambahkan dukungan PostgreSQL untuk deployment cloud. Jika `DATABASE_URL` kosong, aplikasi tetap memakai SQLite untuk pengembangan lokal Windows.

## Fitur yang tersedia
- Akun admin dan peserta; registrasi dan login.
- Bank soal POLRI dan CPNS.
- Tambah, lihat, filter, dan hapus soal.
- Import massal XLSX, DOCX, dan PDF berbasis teks.
- Latihan pilihan ganda, penilaian, pembahasan, dan riwayat.
- Pengaturan status Premium secara manual oleh admin.
- Endpoint pemeriksaan `/health`.
- PostgreSQL melalui `DATABASE_URL`; SQLite lokal tetap didukung.

## Jalankan lokal di Windows
1. Install Python 3.11 atau 3.12 dari https://www.python.org/downloads/ dan centang **Add Python to PATH**.
2. Ekstrak ZIP, buka folder `psikotes-pro`.
3. Klik address bar File Explorer, ketik `cmd`, lalu Enter.
4. Jalankan perintah berikut satu per satu:

```bat
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
py app.py
```

5. Buka http://127.0.0.1:5000.

Akun lokal pertama: username `admin`, password `admin12345`. Ganti kredensial lokal sebelum menyimpan data penting. Jangan memakai password contoh ini di website publik.

## Format upload
Gunakan `static/template_soal.xlsx`. Header yang dikenali: `program | kategori | pertanyaan | A | B | C | D | E | kunci | pembahasan`. Untuk DOCX/PDF berbasis teks, gunakan format `SOAL: ...`, baris `A. ...` sampai `E. ...`, `KUNCI: B`, dan `PEMBAHASAN: ...`. PDF scan/foto belum didukung OCR.

## Deploy gratis: GitHub + Supabase + Render
Gratis cocok untuk demo, uji coba, dan pilot kecil; bukan jaminan layanan produksi. Render Free tidur setelah 15 menit tanpa trafik dan request pertama setelah tidur perlu waktu bangun. Filesystem Render Free bersifat sementara, jadi database harus di luar filesystem aplikasi. Supabase Free menyediakan PostgreSQL, tetapi project dapat dijeda setelah sekitar 7 hari aktivitas database rendah. Periksa batas dan ketentuan terbaru sebelum mengandalkan layanan ini.

### A. Buat database Supabase
1. Buat akun di https://supabase.com/ lalu pilih **New project**.
2. Pilih organisasi, nama project `psikotes-pro`, dan buat password database yang kuat. Simpan password itu secara privat.
3. Tunggu sampai project selesai dibuat.
4. Buka **Connect** pada project. Pilih **Session pooler** (bukan Direct connection jika dashboard menawarkan keduanya), lalu salin connection string URI PostgreSQL.
5. Ganti placeholder password di URI dengan password database Anda. Jika password mengandung karakter khusus, gunakan URL-encoding atau buat password yang aman untuk URI.
6. Jangan pernah menaruh URI ini di file source code, README publik, atau chat publik. URI ini akan dimasukkan sebagai environment variable `DATABASE_URL` di Render.

Aplikasi membuat tabel `users`, `questions`, dan `attempts` otomatis pada startup pertama. Soal contoh POLRI/CPNS juga dibuat jika tabel soal masih kosong.

### B. Unggah source code ke GitHub (tanpa command line)
1. Buka https://github.com/ dan buat akun atau login.
2. Klik **New repository**. Isi nama `psikotes-pro`, pilih **Private**, lalu buat repository.
3. Pada repository, pilih **Add file → Upload files**.
4. Dari folder hasil ekstrak, unggah isi folder `psikotes-pro` (file `app.py`, `requirements.txt`, `render.yaml`, folder `templates`, `static`, `uploads`, dan file lainnya). Jangan unggah folder `.venv`, file `.env`, database `.db`, atau password.
5. Klik **Commit changes**.

Jika upload web tidak menerima folder sekaligus, buka folder proyek di File Explorer, pilih file dan folder yang diperlukan, lalu seret ke area upload GitHub. Pastikan `render.yaml` berada di root repository, sejajar dengan `app.py`.

### C. Deploy ke Render
1. Buka https://render.com/ dan daftar/login.
2. Pilih **New → Blueprint** (atau opsi deploy dari repository), lalu hubungkan GitHub jika diminta.
3. Pilih repository `psikotes-pro`. Render membaca `render.yaml` dan menyiapkan Web Service.
4. Isi environment variables yang diminta:
   - `DATABASE_URL`: URI PostgreSQL Session Pooler dari Supabase.
   - `ADMIN_PASSWORD`: password admin baru yang kuat dan unik (minimal 12 karakter disarankan).
   - `ADMIN_USERNAME`: `admin` atau username admin pilihan Anda.
   - `SECRET_KEY`: jika tidak otomatis dibuat oleh Blueprint, isi string acak panjang dan rahasia.
5. Pilih Free jika ditawarkan, lalu jalankan deploy.
6. Buka **Logs**. Tunggu sampai build dan deploy berhasil.
7. Buka URL `https://nama-service.onrender.com` yang dibuat Render.
8. Login admin dengan username dan password environment yang Anda atur. Jangan bagikan kredensial ini.

### D. Tes setelah online
- Buka `/health`; hasil yang benar adalah JSON `{"status":"ok","app":"PSIKOTES PRO"}`.
- Login sebagai admin.
- Pastikan dashboard menampilkan soal contoh.
- Buat akun peserta baru dari halaman registrasi.
- Login sebagai peserta, jalankan latihan, dan pastikan riwayat tersimpan.
- Login kembali sebagai admin dan uji import menggunakan template Excel.
- Restart/redeploy lalu cek kembali apakah soal, akun, dan riwayat masih ada. Data harus tetap ada karena disimpan di Supabase PostgreSQL.

## Catatan penting sebelum dipakai publik
- Render Free memiliki filesystem ephemeral. Upload diproses sementara dan dihapus setelah import; jangan menambahkan penyimpanan gambar permanen ke folder lokal. Untuk gambar/berkas permanen, integrasikan object storage persisten (misalnya Supabase Storage) pada tahap berikutnya.
- Supabase Free dapat pause setelah periode tidak aktif dan tidak menyediakan backup otomatis seperti paket berbayar. Ekspor/backup database secara berkala dan uji pemulihan.
- Render Free dapat sleep setelah 15 menit tanpa trafik; cold start dapat memakan waktu sekitar satu menit.
- MVP belum memiliki CSRF protection, rate limiting, alur reset password, email verifikasi, audit log, pembayaran otomatis, OCR scan, preview staging import, dan CAT penuh dengan timer/autosave. Jangan gunakan untuk ujian resmi atau data sensitif sebelum audit keamanan dan pengembangan fitur tersebut.
- Status Premium saat ini diubah manual oleh admin; belum ada payment gateway.
- Ubah `ADMIN_PASSWORD` sejak awal deploy. Jangan gunakan akun/password contoh untuk website publik.
- `SECRET_KEY`, `DATABASE_URL`, dan `ADMIN_PASSWORD` harus disimpan sebagai environment variables privat di Render, bukan di GitHub.
- Lakukan uji beban, keamanan, privasi, dan backup sebelum membuka pendaftaran umum.
