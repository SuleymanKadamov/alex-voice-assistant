# CMD (Komut İstemi) — Sıfırdan Pratik Rehber

Bu rehber seni sıfırdan alır. Her bölümde önce **ne işe yaradığını**, sonra
**yazacağın komutu**, sonra da **hemen dene** kısmını göreceksin. Acele etme,
bir bölümü denemeden diğerine geçme.

---

## 0. CMD nedir, neden öğreniyorsun?

CMD = Windows'un metin ekranı. Fareyle tıklayarak yaptığın işleri (klasör aç,
dosya kopyala, ağ bilgisi gör) **yazarak** ve çok daha hızlı yaparsın. Bir
geliştirici olarak git, python, npm gibi araçları hep buradan çalıştıracaksın.
Yani bu senin için "ekstra" değil, mesleğin temel aleti.

**Aç:** `Windows tuşu` → `cmd` yaz → Enter. (Yönetici gerekirse: cmd'ye sağ tık →
"Yönetici olarak çalıştır".)

---

## 1. Bir komutun yapısı

Her komut şu kalıptadır:

```
komut  seçenekler  hedef
```

Örnek: `dir /w C:\Users`
- `dir` = komut (listele)
- `/w` = seçenek (geniş görünüm)
- `C:\Users` = hedef (nereyi)

İki altın kural:
- Bir komutun ne yaptığını merak edersen sonuna `/?` ekle: `dir /?`
- İçinde boşluk olan yolları tırnak içine al: `cd "Program Files"`

---

## 2. Nerede olduğunu bilmek (gezinme)

| Komut | Ne yapar |
|---|---|
| `cd` | Şu an hangi klasördesin gösterir |
| `dir` | Bu klasördeki dosya/klasörleri listeler |
| `cd Masaüstü` | Masaüstü klasörüne girer |
| `cd ..` | Bir üst klasöre çıkar |
| `cd \` | Sürücünün köküne (C:\) gider |
| `D:` | D sürücüsüne geçer (sadece harf + iki nokta) |
| `cls` | Ekranı temizler |

**Hemen dene:**
```
cd
dir
cd Desktop
dir
cd ..
```

> İpucu: Klasör adının ilk birkaç harfini yaz, **Tab** tuşuna bas — gerisini
> otomatik tamamlar. Bu en çok zaman kazandıran numaradır.

---

## 3. Klasör ve dosya işleri

| Komut | Örnek | Ne yapar |
|---|---|---|
| `mkdir` | `mkdir Proje` | "Proje" klasörü oluşturur |
| `rmdir` | `rmdir Proje` | Boş klasörü siler |
| `rmdir /s` | `rmdir /s Proje` | İçindekilerle birlikte siler (dikkat!) |
| `copy` | `copy a.txt b.txt` | Dosya kopyalar |
| `move` | `move a.txt Proje\` | Dosya taşır |
| `ren` | `ren a.txt yeni.txt` | Yeniden adlandırır |
| `del` | `del a.txt` | Dosya siler (dikkat!) |
| `type` | `type a.txt` | Dosyanın içini ekrana yazar |
| `echo metin > a.txt` | | Dosya oluşturup içine yazar |
| `echo metin >> a.txt` | | Dosyanın SONUNA ekler |

**Hemen dene** (masaüstünde güvenli bir oyun alanı):
```
cd Desktop
mkdir cmd_deneme
cd cmd_deneme
echo merhaba > not.txt
type not.txt
echo ikinci satir >> not.txt
type not.txt
ren not.txt gunluk.txt
dir
```
Bitince istersen: `cd ..` sonra `rmdir /s cmd_deneme` (sorarsa `E`).

> **Önemli:** `del` ve `rmdir /s` dosyayı Geri Dönüşüm Kutusu'na ATMAZ, doğrudan
> siler. Silmeden önce `dir` ile neyin orada olduğunu gör.

---

## 4. Yönlendirme ve zincirleme (işin güzelleştiği yer)

- `>` çıktıyı dosyaya yazar: `ipconfig > ag.txt`
- `>>` dosyanın sonuna ekler.
- `|` bir komutun çıktısını diğerine verir: `tasklist | find "chrome"`
- `&&` birincisi başarılıysa ikinciyi çalıştır: `mkdir x && cd x`

**Dene:** `tasklist | find "chrome"` → sadece Chrome süreçlerini gösterir.

---

## 5. En çok işine yarayacak sistem komutları

| Komut | Ne gösterir |
|---|---|
| `ipconfig` | IP adresin, ağ bilgin |
| `ipconfig /all` | DNS, MAC dahil her şey |
| `ping google.com` | İnternet/erişim testi |
| `tasklist` | Çalışan tüm programlar |
| `taskkill /im chrome.exe /f` | Chrome'u zorla kapatır |
| `systeminfo` | Bilgisayarın künyesi (RAM, Windows sürümü) |
| `sfc /scannow` | Bozuk sistem dosyalarını onarır (yönetici) |
| `chkdsk` | Disk hatası kontrolü |
| `where python` | Bir programın nerede kurulu olduğunu bulur |
| `cls` | Ekranı temizler |

**Dene:** `ipconfig` → `ping google.com` → `where python`

---

## 6. Küçük numaralar (seni hızlı yapar)

- **Tab** → otomatik tamamlama.
- **Yukarı/Aşağı ok** → önceki komutları geri getirir.
- Yolu kopyalamak için Gezgin'deki klasörün adres çubuğuna tıkla, kopyala,
  CMD'de sağ tık → yapıştır.
- Komutu durdur: **Ctrl + C**.
- `help` → komutların listesi. Herhangi biri için `komut /?`.

---

## 7. Mini alıştırmalar (kendini test et)

1. Masaüstünde `okul` klasörü aç, içine `dersler.txt` oluştur, içine 3 ders adı
   yaz, sonra içeriği ekrana bastır.
2. `ipconfig` çıktısını `ag_bilgisi.txt` adlı dosyaya kaydet, sonra `type` ile oku.
3. Çalışan programlar içinde "explorer" olanı bul (`tasklist | find "explorer"`).

Takıldığın yerde ALEX'e sor: "CMD'de ... nasıl yapılır?" ya da
"şu komutu çalıştır" de, senin yerine çalıştırsın.

---

## 8. Güvenlik — şunları bilmeden çalıştırma

Bu komutlar zarar verebilir; ne yaptığını bilmeden ASLA çalıştırma:
`format`, `del /s /q` (kök dizinde), `rmdir /s` (yanlış klasörde),
`diskpart`, `bcdedit`, kayıt defteri (`reg delete`) silmeleri.
Emin değilsen önce `/?` ile oku ya da ALEX'e "bu komut ne yapar?" diye sor.

Bir sonraki adım: aynı mantık **PowerShell**'de daha güçlüsüyle var. CMD'yi
rahat kullanınca ona da bakarız.
