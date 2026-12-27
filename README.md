# Air Quality Monitor

Pipeline Python 3.11 mengambil data polusi dan cuaca untuk 18 kota di Indonesia.
Daftar kota, koordinat, zona waktu IANA, dan penanda lima kota lama ada di
[`config/cities.json`](config/cities.json). Semua waktu penyimpanan menggunakan UTC.

## Menjalankan secara lokal

Dari root proyek, instal dependensi khusus fetch dan jalankan tes tanpa jaringan.

```powershell
python -m pip install "requests>=2.31.0"
python -m unittest discover -s tests -p test_pipeline.py -v
```

Untuk uji fetch ringan, set `OWM_API_KEY` di environment dari
[OpenWeatherMap Air Pollution](https://openweathermap.org/api/air-pollution).
Perintah berikut menulis ke `data/air_quality.db`. Tanpa batas kota, fetch memproses 18 kota.

```powershell
python src/fetch_data.py --limit-cities 2
```

Pada migrasi pertama, pipeline menyalin database lama dengan SQLite Backup API
ke `data/air_quality.db.<id>.bak`, lalu menambahkan tabel dan view.
Skema, ID dan timestamp pengukuran udara lama tetap utuh.

## Alur data

1. Simpan data OWM ke `air_quality_readings` dan commit transaksi sebelum mengambil cuaca.
   Kunci uniknya adalah `(city, timestamp_utc)`. AQI mengikuti skala OWM 1–5.
2. Ambil 24 jam sebelumnya dan jam berjalan dari
   [Open-Meteo Forecast](https://open-meteo.com/en/docs).
   Tabel `weather_observations` menyimpan suhu (°C), kelembapan (%), kecepatan
   angin (m/s), arah angin (°), presipitasi (mm), dan tekanan permukaan (hPa).
   Kuncinya adalah `(city, timestamp_utc, source)`.
3. Gunakan view `air_quality_weather` untuk menggabungkan pengukuran dengan
   cuaca pada awal jam UTC yang sama. Misalnya, 04:13 UTC menggunakan 04:00 UTC.
   Arsip `historical` diprioritaskan di atas `forecast`. Pengukuran tanpa cuaca
   tetap muncul dengan kolom cuaca NULL.
4. Cek status, waktu mulai dan selesai, jumlah insert aktual, serta ringkasan
   kesalahan di `pipeline_runs`. Timeout atau kegagalan Open-Meteo saat fetch
   rutin menghasilkan status `partial` bila ada respons OWM yang valid.

Kedua API dibatasi tiga percobaan untuk HTTP 429. Jika `Retry-After` valid
(detik atau tanggal HTTP), klien menunggu sesuai header atau berhenti bila
waktu tersisa tidak cukup. Tanpa header valid, jeda dimulai dari 0,5 detik
lalu 1 detik, ditambah jitter hingga 0,25 detik.

Saat inisialisasi berikutnya, kolom JSON `pipeline_runs.validation_summary`
ditambahkan tanpa mengubah log lama. Untuk tiap sumber (`air`, `weather`),
`valid` menghitung baris yang lolos termasuk yang sudah tersimpan, `missing`
menghitung slot yang tidak terpenuhi, dan `rejected` menghitung baris yang
ditolak. Satu baris ditolak bisa sekaligus menyebabkan satu slot hilang.
OWM menerima pengukuran maksimal 24 jam lalu dengan toleransi 5 menit
ke depan. Cuaca diperiksa terhadap jam UTC yang diminta dan jam OWM.
Jika timestamp tidak valid, duplikat, atau panjang array berbeda, seluruh
batch cuaca kota tersebut ditolak. Gap tetap memungkinkan jam valid disimpan.

## Backfill cuaca

```powershell
python src/backfill_weather.py
```

[Open-Meteo Historical Weather](https://open-meteo.com/en/docs/historical-weather-api)
tidak membutuhkan API key. Backfill mulai 22 Juli 2026 sampai jam UTC berjalan,
hanya untuk Jakarta, Surabaya, Bandung, Medan, dan Makassar. Setiap transaksi
mencakup maksimal 31 hari untuk satu kota. Jalankan ulang untuk melengkapi
jam arsip yang belum tersedia. Rentang lengkap dilewati. Backfill tidak
menambahkan data polusi.

## GitHub Actions

Simpan `OWM_API_KEY` sebagai repository secret. Workflow
[`fetch_daily.yml`](.github/workflows/fetch_daily.yml) berjalan setiap tiga jam
(`0 */3 * * *` UTC) atau melalui **Run workflow**. Centang `backfill` untuk
menjalankan hanya backfill cuaca. Workflow penulis database menggunakan grup
konkurensi `air-quality-db-writer`.

Workflow memeriksa `PRAGMA quick_check` sebelum commit database. Jika semua
permintaan OWM gagal, workflow menyimpan log kegagalan terlebih dahulu lalu
menandai run gagal. Error SQLite menghentikan publikasi.
