# Air Quality Monitor

[**Live Dashboard**](https://air-quality-monitor-czt3x28vialbsms89ybgrh.streamlit.app/)

Aplikasi berjalan dari repositori ini dengan data dan artefak prediksi
yang diperbarui otomatis oleh GitHub Actions.

Dashboard interaktif untuk memantau **enam polutan di 18 kota Indonesia** dan
melihat prediksi **PM2.5 selama 24 jam** sejak observasi terakhir tiap kota.
GitHub Actions menjalankan pengambilan data dan pelatihan secara terpisah.
Streamlit hanya membaca SQLite dan hasil prediksi JSON.

## Menjalankan dashboard secara lokal

Gunakan Python 3.11 dari direktori utama proyek. Repositori sudah menyertakan
database dan artefak prediksi sehingga dashboard dapat dijalankan tanpa kunci API
atau pelatihan ulang.

```powershell
python -m pip install -r requirements.txt
streamlit run dashboard/app.py --server.fileWatcherType none
```

Opsi tersebut menonaktifkan pemantauan perubahan berkas untuk menghemat memori.
[`requirements.txt`](requirements.txt) mencakup Streamlit, pandas, Plotly, dan
Requests. Hanya proses pelatihan di GitHub Actions yang perlu memasang
[`requirements-ml.txt`](requirements-ml.txt) berisi NumPy dan pandas.
Prophet bersifat opsional dan dipasang terpisah.

## Membaca dashboard

Pilih kota dan riwayat 7, 14, atau 30 hari. Periode dihitung mundur dari
observasi terakhir kota tersebut. Waktu disimpan dalam **UTC**. Dashboard
menampilkan observasi dan prediksi semua kota dalam **WIB (UTC+7)**.
Log pipeline mempertahankan offset waktu aslinya.

- **Publik / Health Advisory** menampilkan kategori kualitas udara, saran
  aktivitas, kartu kota, peta, tren, pola per jam, dan prediksi PM2.5.
- **Analis / Teknis** menambahkan deteksi anomali (|z| ≥ 3), korelasi Pearson
  dengan cuaca, metrik tiap model, dan hingga 20 log eksekusi terakhir.
- Kedua mode mendukung unduhan CSV dan eksplorasi **PM2.5, PM10, CO, NO₂,
  O₃, dan SO₂** dalam µg/m³. Pada peta, warna menunjukkan kategori AQI
  dan ukuran titik menunjukkan konsentrasi PM2.5.

### Kategori dan acuan PM2.5

Dashboard menggunakan AQI OpenWeatherMap (OWM) skala 1 sampai 5.
Nilai 1 berarti **Baik** dan 2 **Sedang**. Pengelompokan nilai **3 sampai 5
sebagai Tidak Sehat** merupakan kebijakan konservatif dashboard.

[Grafik tren](dashboard/components/trend_chart.py) memakai dua acuan untuk
**rerata PM2.5 selama 24 jam**.

- [Pedoman WHO 2021](https://iris.who.int/bitstream/handle/10665/345329/9789240034228-eng.pdf#page=112) sebesar **15 µg/m³** (persentil ke-99 tahunan).
- [Baku mutu nasional, PP 22 Tahun 2021 Lampiran VII](https://lh.gunungkidulkab.go.id/wp-content/uploads/2024/08/85Lampiran-VII-Salinan-PP-Nomor-22-Tahun-2021.pdf) sebesar **55 µg/m³**.

Titik berlian menunjukkan rerata dari jam yang teramati pada hari WIB yang
tercakup penuh dalam periode pilihan, dengan minimal enam jam teramati.
Tanggal awal dan akhir hanya menampilkan observasi. Pembacaan sesaat tidak
menentukan kepatuhan terhadap baku mutu.

### Ketersediaan dan keterbatasan data

- Observasi berusia lebih dari enam jam ditandai **Usang**. Grafik prediksi
  menampilkan peringatan tersendiri jika seluruh waktu prediksi sudah berlalu.
- Kota dengan status `insufficient_history` tetap dapat menampilkan observasi.
  Dashboard menampilkan keterangan selama prediksi belum tersedia.
- Data global OWM pada satu koordinat per kota dapat melewatkan variasi
  antarlingkungan dan lonjakan polusi setempat. Gunakan pengukuran sensor
  darat lokal untuk memeriksa kondisi di lokasi tertentu.

## Alur data

1. [Pengambilan data](src/fetch_data.py) menggunakan koordinat dari
   [daftar kota](config/cities.json), yang juga memuat pulau, zona waktu IANA,
   dan penanda lima kota awal. Pipeline menyimpan data
   [OpenWeatherMap Air Pollution](https://openweathermap.org/api/air-pollution)
   ke `air_quality_readings` dan menyelesaikan transaksi sebelum mengambil cuaca.
   Kunci unik `(city, timestamp_utc)` mencegah duplikasi.
2. [Open-Meteo Forecast](https://open-meteo.com/en/docs) menyediakan data
   24 jam sebelumnya dan jam berjalan. Tabel `weather_observations` menyimpan
   suhu (°C), kelembapan (%), kecepatan angin (m/s), arah angin (°),
   presipitasi (mm), dan tekanan permukaan (hPa). Kunci
   `(city, timestamp_utc, source)` mempertahankan entri pertama tiap sumber.
3. [View SQLite](src/database.py) `air_quality_weather` memakai `LEFT JOIN`
   berdasarkan kota dan awal jam UTC. Pengukuran pukul 04:13 UTC dipasangkan
   dengan cuaca pukul 04:00 UTC. Arsip `historical` diprioritaskan di atas
   `forecast`. Tanpa pasangan, pengukuran tetap muncul dengan cuaca `NULL`.
4. [Pelatihan per kota](src/train_forecast.py) membaca SQLite dalam mode
   baca-saja dan mengekspor satu berkas ringan `data/artifacts/*.json` per kota.
   [Artefak](data/artifacts/) yang siap digunakan memuat status, model terpilih,
   metrik, waktu awal prediksi, dan delapan prediksi dengan interval tiga jam.
5. [Dashboard Streamlit](dashboard/app.py) **sepenuhnya bebas inferensi**.
   [Lapisan data](dashboard/utils/data.py) membuka `data/air_quality.db`
   dengan `?mode=ro` dan membaca prediksi langsung dari JSON. Dashboard
   tidak memuat atau menjalankan model.

## Prediksi dan evaluasi PM2.5

**Pencegahan kebocoran data.** [Kueri pelatihan](src/forecast_models.py)
memilih cuaca terbaru dari tiga jam sebelum pengukuran hingga awal jam
pengukuran UTC. Pada jam yang sama, arsip historis diutamakan. Backfill
historis diterima meski diunduh belakangan. Untuk `forecast`, waktu pengambilan
(`fetched_at`) harus paling lambat saat pengukuran udara. Aturan ini menolak
revisi prakiraan yang baru tersedia setelah pengukuran.

**Evaluasi rolling origin.** Pelatihan memerlukan rentang minimal 14 hari,
observasi pada sedikitnya 14 tanggal UTC berbeda, dan minimal dua titik awal
evaluasi yang valid. Jika salah satu syarat belum terpenuhi, artefak berstatus
`insufficient_history` dengan metrik dan prediksi kosong.

Setelah minimal tujuh hari awal, [evaluasi](src/forecast.py) menggeser titik
awal prediksi per hari. Setiap model hanya melihat riwayat sebelum periode
yang diprediksi. Nilai PM2.5 yang hilang diisi dari masa lalu untuk masukan
model. Hanya observasi aktual yang dipakai sebagai target evaluasi.
Dari maksimal sepuluh periode, hingga tiga periode terakhir disisihkan untuk
pengujian. **MAE validasi terendah** menentukan urutan model untuk dilatih
ulang pada seluruh riwayat.

### Kandidat dan interpretasi hasil

- **Naive** mengulang nilai terakhir. **Seasonal naive** mengulang delapan
  interval terakhir untuk mengikuti pola harian.
- **ETS(A,N,N)** menggunakan pemulusan eksponensial sederhana. Jika α optimal
  = 1,0, setiap observasi menggantikan seluruh estimasi level sebelumnya.
  Prediksinya sama dengan naive karena keduanya mengulang nilai terakhir.
- **Ridge** dilatih terpisah untuk tiap horizon menggunakan riwayat PM2.5,
  cuaca, dan pola jam. Pada sampel kecil, model dasar dapat mengungguli Ridge.
  Dalam artefak [Bandung](data/artifacts/Bandung.json), MAE uji naive lebih
  rendah daripada Ridge. Di [Medan](data/artifacts/Medan.json), Ridge lebih
  unggul. Hasil dapat berubah setelah pelatihan berikutnya.
- **Prophet** dapat diikutsertakan melalui `workflow_dispatch`. Jika instalasi
  atau pelatihannya gagal, proses berlanjut dengan kandidat lain.

**MAE dan RMSE (µg/m³)** menjadi metrik utama. MAE menunjukkan rata-rata
besar kesalahan, sedangkan RMSE memberi bobot lebih besar pada kesalahan
besar. MAPE dapat membesar saat PM2.5 aktual mendekati nol. Nilai aktual nol
dikecualikan dari MAPE sehingga jumlah sampelnya (`n_mape`) bisa lebih kecil
dari `n`. Pita grafik ±1 RMSE validasi dengan batas bawah nol menggambarkan
skala kesalahan tanpa menjamin tingkat cakupan tertentu.

## Otomatisasi GitHub Actions

Kedua workflow memakai `concurrency.group` yang sama, `air-quality-db-writer`,
dengan `cancel-in-progress: false` agar publikasi database dan artefak tidak
berjalan bersamaan. Keduanya juga dapat dijalankan melalui **Run workflow**.

- [Pengambilan data](.github/workflows/fetch_daily.yml) dijadwalkan setiap
  tiga jam (`0 */3 * * *` UTC). Simpan `OWM_API_KEY` sebagai secret repositori.
  Pilih `backfill` untuk menjalankan pengisian arsip cuaca saja.
- [Pelatihan](.github/workflows/train_forecast.yml) dijadwalkan setiap hari
  pukul 01:40 UTC atau 08:40 WIB (`40 1 * * *` UTC). Workflow menjalankan
  tes prediksi sebelum melatih model dan memublikasikan perubahan JSON pada
  cabang Git. Aktifkan opsi `prophet` saat menjalankan workflow secara manual.

Workflow pengambilan data memeriksa `PRAGMA quick_check` sebelum melakukan
commit database. Jika seluruh permintaan OWM gagal, workflow menyimpan log
kegagalan dahulu lalu menandai eksekusi gagal. Kesalahan SQLite menghentikan
publikasi.

## Pengujian dan pemeliharaan lokal

Setelah memasang dependensi dashboard, jalankan tes pipeline tanpa jaringan.

```powershell
python -m unittest discover -s tests -p test_pipeline.py -v
```

### Pengambilan data dan backfill

Kedua perintah berikut **menulis ke `data/air_quality.db`**. Untuk pengambilan
rutin, atur variabel lingkungan `OWM_API_KEY` terlebih dahulu. Hilangkan
`--limit-cities 2` untuk memproses seluruh 18 kota.

```powershell
python src/fetch_data.py --limit-cities 2
```

[Open-Meteo Historical Weather](https://open-meteo.com/en/docs/historical-weather-api)
tidak memerlukan kunci API. Backfill hanya mengisi cuaca untuk Jakarta,
Surabaya, Bandung, Medan, dan Makassar sejak 22 Juli 2026 hingga jam UTC
berjalan. Setiap transaksi mencakup maksimal 31 hari per kota. Jalankan
ulang untuk mengisi celah arsip. Rentang lengkap dilewati dan data polusi
tidak berubah.

```powershell
python src/backfill_weather.py
```

### Integritas data dan log

Saat migrasi pertama database lama yang belum memiliki tabel cuaca, SQLite
Backup API membuat salinan `data/air_quality.db.<id>.bak`. Penambahan tabel
dan view mempertahankan skema, ID, dan waktu pengukuran udara lama.
Inisialisasi juga menambahkan kolom `validation_summary` jika belum ada
tanpa mengubah isi log lama.

- **Status eksekusi.** `pipeline_runs` mencatat waktu mulai dan selesai,
  status, jumlah data yang benar-benar ditambahkan, dan ringkasan kesalahan.
  Jika setidaknya satu respons OWM valid, kegagalan atau waktu tunggu
  Open-Meteo yang terlampaui menghasilkan status `partial`.
- **Hasil validasi.** Untuk `air` dan `weather`, JSON `validation_summary`
  mencatat data yang lolos termasuk duplikat yang sudah tersimpan (`valid`),
  slot yang belum terpenuhi (`missing`), dan data yang ditolak (`rejected`).
  Satu penolakan juga dapat menyebabkan satu slot hilang.
- **Validasi waktu.** Pipeline menerima pengukuran OWM hingga 24 jam lalu
  dengan toleransi lima menit ke depan. Cuaca diperiksa terhadap jam UTC
  yang diminta dan jam OWM. Waktu tidak valid, duplikat, atau panjang larik
  yang berbeda menyebabkan seluruh respons cuaca kota tersebut ditolak.
  Jika hanya ada celah waktu, jam valid tetap disimpan.
- **Pembatasan permintaan.** Untuk HTTP 429, kedua API dibatasi tiga
  percobaan. Klien mengikuti `Retry-After` yang valid (detik atau tanggal HTTP)
  atau berhenti jika waktu tersisa tidak cukup. Tanpa nilai valid, jeda
  berturut-turut 0,5 dan 1 detik ditambah waktu acak hingga 0,25 detik.
