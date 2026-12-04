# PlayTrack 1.2.0

Windows 10 ve Windows 11 icin hafif oyun kutuphanesi ve oynama suresi takipcisi.

## Kurulum

1. ZIP dosyasini tek bir klasore cikart.
2. `Kurulum.bat` dosyasina cift tikla. Alternatif olarak `install_windows.bat` dosyasini calistir.
3. Kurulum otomatik olarak gerekli Python 3.13 ortamini hazirlar, PlayTrack.exe dosyasini olusturur ve bilgisayara kopyalar.
4. Kurulum bittiginde masaustundeki veya Baslat Menusu'ndeki PlayTrack kisayolunu kullan.

Kurulum Windows 10 ve Windows 11 icin tasarlanmistir. Python 3.13.17 resmi Python.org dagitimindan indirilir. Bilgisayarda Python 3.13 varsa onu kullanir. Yoksa Python'u sadece gecici derleme klasorune kurar. Mevcut Python kurulumunu degistirmez, PATH ayarini duzenlemez ve Python'u sistem geneline yuklemez. Derleme tamamlaninca gecici ortam silinir.

Ilk kurulum icin internet baglantisi gerekir; Python paketleri ve derleme bilesenleri pip ile indirilir. Derleme araclari guncel surumlerle (PyInstaller 6.22.3+, psutil 7.2.2+, Pillow 13.0.0+) hazirlanir. PlayTrack.exe olusturulduktan sonra programi calistirmak icin Python kurulu kalmasi gerekmez.

## Ozellikler

- Oyunlarin `.exe` dosyasini secerek kutuphaneye ekleme
- Secilen oyunu ve alt islemlerini onayla kapatma (Gorev Yoneticisi benzeri)
- Launcher icinden oyun baslatma
- Oyun islemlerini otomatik algilama
- Oyun basina toplam oynama suresi
- Son oturumlarin gecmisi
- Yerel SQLite veritabaninda kalici kayit
- Koyu ve acik tema; secim sonraki acilislarda korunur
- Pencere kapatildiginda sistem tepsisinde izlemeyi surdurme
- Masaustu ve Baslat Menusu kisayollari
- Windows Uygulamalar listesinden kaldirma

## Dusuk kaynak kullanimi

- Oyun kapaliyken surec taramasi 5 saniyede bir yapilir.
- Takip edilen oyun acikken tarama 3 saniyede bir yapilir.
- Sure veritabanina yaklasik 5 saniyede bir toplu kaydedilir.
- Gorunen arayuz 15 saniyede bir yenilenir; pencere tepsiye gizliyken arayuz yenilemesi yapilmaz.
- Surekli animasyon, oyun kapagi indirme veya agir arka plan servisi yoktur.

Sifir CPU/disk kullanimi garanti edilemez. Bu ayarlar takip hassasiyeti ile dusuk kaynak tuketimi arasinda denge kurar. Surec adi eslesmesinden sonra yalnizca ilgili EXE yolunu kontrol eder; tum sistem sureclerinin dosya yolu her taramada sorgulanmaz.

## Kullanim

1. `Oyun ekle` dugmesine bas.
2. Oyunun `.exe` dosyasini sec. Oyun adi ve islem adi otomatik doldurulur.
3. Oyunu secip `Baslat` dugmesine bas veya oyunun otomatik algilanmasini bekle.
4. Oyunu kapatmak icin `Oyunu Kapat` dugmesine bas; listelenen PID ve dosya yolunu kontrol edip onayla.
5. Sag ustteki dugme ile koyu/acik moda gec.
6. Pencereyi X ile kapatirsan PlayTrack sistem tepsisinde calismayi surdurur. Tamamen kapatmak icin tepsi simgesine sag tiklayip `Cikis` sec.

Bazi oyun baslaticilari asil oyun icin ayri bir islem baslatir. Sure yanlis algilaniyorsa oyun ekleme penceresindeki islem adini Gorev Yoneticisi'nde gorunen asil oyun EXE adi olarak duzenle. Ozel islem adi kullanildiginda kapatma penceresi eslesen islem adlarini ve PID/dosya yollarini gosterir; onaylamadan once listeyi kontrol et. Varsayilan eslesme, ayni isimli baska bir uygulamayi yanlislikla kapatmamak icin tam EXE yolunu dogrular.

## Kaldirma

Baslat Menusu'ndeki `PlayTrack Kaldir` kisayolunu veya kurulu klasordeki `Uninstall_PlayTrack.bat` dosyasini kullan. Alternatif olarak Windows Ayarlar > Uygulamalar listesindeki PlayTrack kaydini kaldir.

Kaldirici oyun listesini, oynama suresi gecmisini ve tema tercihini varsayilan olarak korur. Verileri silmek icin kaldirici sorusuna `E` yanitini ver.

## Verilerin konumu

`%LOCALAPPDATA%\PlayTrack\playtrack.sqlite3`

Program guncellenirken bu klasor silinmez.

## Sure takibi dogrulugu

Oyun sureci Windows islem listesinden algilanir. Tarama araligi nedeniyle normal kullanimda baslangic/bittis tespiti birkac saniye sapabilir. PlayTrack tamamen kapaliyken oyun acilip kapanirsa bu sureyi kesin olarak algilayamaz. En saglikli kullanim icin pencereyi kapatmak yerine sistem tepsisinde calisir birak.

## Test ve teknik notlar

- `tests\test_process_matching.py` dosyasi surec eslestirme kurallarini test eder.
- Varsayilan takipte EXE dosya yolu da eslesmelidir; ayni adli farkli bir uygulama yanlislikla oyun kabul edilmez.
- Oyun kapatma, onaydan sonra eslesen islemi ve alt islemlerini sonlandirir. Koruma/izin engeline takilan islemler icin yonetici izni gerekebilir.
- Windows 10/11 icin paketleme hedeflenmistir; Windows uzerinde son EXE derleme ve gercek oyun sureci testi bu ortamda yapilamadi.

## Dosyalar

- `Kurulum.bat` - kolay kurulum girisi
- `install_windows.bat` - asil kurulum betigi
- `ensure_python.bat` - Python kontrolu ve gecici hazirlama
- `build_windows.bat` - yalnizca EXE derlemek icin
- `Kaldir.bat` / `uninstall_windows.bat` - kaldirma
- `create_shortcuts.ps1` - kisayol ve Windows kaldirma kaydi
- `PlayTrack.py` - uygulama kaynak kodu
