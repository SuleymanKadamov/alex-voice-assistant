# Kali Linux & Güvenlik — Etik ve Gerçekçi Başlangıç Rehberi

Bunu açıkça ve dostça söyleyeyim: sana **güvenliği** öğretmekten mutluluk
duyarım — ama "başkasını hacklemeyi" değil. İkisi aynı şey değil. Birincisi
seni değerli, aranan bir geliştirici/uzman yapar; ikincisi suçtur ve hayatını
mahveder. İyi haber: saldırının **nasıl çalıştığını** öğrenmek, tam da
**savunmayı** öğrenmenin yoludur. Bu rehber seni o yola koyar.

---

## 0. Çizgi nerede? (önce bunu oku)

- **Yasal ve etik:** Sadece **kendi** sistemlerinde ya da sana **yazılı izin**
  verilmiş sistemlerde test yaparsın. İzinsiz bir sisteme girmek/denemek —
  başarılı olmasan bile — Türkiye'de ve her yerde suçtur (TCK 243-245).
- **Pratik alanın:** Kendi kurduğun sanal makineler, `TryHackMe`, `HackTheBox`,
  `OWASP Juice Shop` gibi **bilerek savunmasız bırakılmış** eğitim ortamları.
  Burada istediğin kadar "saldır" — çünkü senin içindir.
- Bu rehber tam olarak bunun için: güvenliği **savunma** gözüyle öğrenmek.

---

## 1. Kali Linux nedir?

Kali, içinde yüzlerce güvenlik aracı hazır gelen bir Linux dağıtımıdır.
Güvenlik uzmanları (pentester'lar) sistemlerdeki açıkları **sahipleri adına,
izinle** bulup rapor etmek için kullanır. Yani bir "saldırı aleti" değil, bir
"denetim aleti"dir — tıpkı bir çilingirin maymuncuğu gibi: işini bilen için
meslek aracı, kötü niyetli için suç aleti. Fark **izin**dir.

---

## 2. Güvenli laboratuvar kur (bilgisayarını riske atmadan)

Senin bilgisayarında zaten **VirtualBox** var — harika, hazırız.

1. **VirtualBox**'ı aç (kuruluysa). Değilse virtualbox.org'dan kur.
2. **Kali**'yi indir: kali.org → "Virtual Machines" → VirtualBox imajı (hazır gelir).
3. İmajı VirtualBox'a "İçe Aktar" (Import Appliance) ile ekle, başlat.
4. İkinci bir VM olarak **savunmasız hedef** kur: `OWASP Juice Shop` ya da
   `Metasploitable`. Böylece "saldırı" denemelerini **kendi** hedefinde yaparsın.

Ağ ayarı: iki VM'i **Internal/Host-only** ağa koy ki dış dünyaya temas etmesin.
Böylece tamamen izole, güvenli bir oyun alanın olur.

---

## 3. Önce Linux temeli (bu olmadan Kali işe yaramaz)

Kali bir Linux. CMD'yi öğrendin ya — Linux terminali de benzer mantık:

| Linux | Karşılığı | Ne yapar |
|---|---|---|
| `pwd` | `cd` (Windows) | Neredeyim |
| `ls` | `dir` | Listele |
| `cd` | `cd` | Klasör değiştir |
| `cat` | `type` | Dosya içeriği |
| `cp` / `mv` / `rm` | `copy`/`move`/`del` | Kopyala/taşı/sil |
| `sudo` | "Yönetici olarak" | Yetkiyle çalıştır |
| `apt install` | — | Program kur |

Bunları Kali terminalinde rahatça kullanana kadar araçlara geçme.

---

## 4. Öğrenme sırası (savunma odaklı yol haritası)

Sıra önemli; atlama:

1. **Ağ temelleri:** IP, port, DNS, HTTP nedir? (Bir saldırıyı anlamak için önce
   sistemin nasıl konuştuğunu anlamalısın.)
2. **Linux rahatlığı:** yukarıdaki komutlar + dosya izinleri.
3. **Keşif (recon):** bir sistemde hangi servisler açık? `nmap` ile **kendi**
   VM'ini tara. Amaç: "açık kapıları" görüp sonra **kapatmayı** öğrenmek.
4. **Web güvenliği:** `OWASP Top 10` (SQL injection, XSS...). Juice Shop'ta
   bunları **kendi hedefinde** dene, sonra **kendi** web projelerinde bu açıkların
   olmadığından emin ol. (Senin Fast & Fresh / Fısıltı projelerin için birebir.)
5. **Savunma:** gördüğün her açığı "ben geliştirici olarak bunu nasıl engellerim?"
   diye çevir. Asıl değer burada.

---

## 5. Senin için en kârlı kısım: "güvenli geliştirici" olmak

Sen zaten web projeleri yapıyorsun. Güvenliği öğrenmenin sana en somut faydası:
- Form girişlerini doğrulama (SQL injection'a karşı).
- Kullanıcı verisini ve parolaları doğru saklama (hash'leme).
- HTTPS, oturum/çerez güvenliği, yetki kontrolleri.
- Bağımlılıkları güncel tutmak (bilinen açıklar).

Bunları bilen bir freelancer, bilmeyenden ayrışır ve daha çok kazanır. Kali
öğrenmenin "havalı" tarafı bu sakin tarafına hizmet etmeli.

---

## 6. Ücretsiz, yasal pratik alanları

- **TryHackMe** (tryhackme.com) — sıfırdan, rehberli, en iyi başlangıç.
- **HackTheBox Academy** — biraz daha ileri.
- **OWASP Juice Shop** — web açıklarını kendi hedefinde dene.
- **OverTheWire (Bandit)** — Linux + terminal becerisi için oyunlaştırılmış.

Hepsi "saldırmayı" **izinli, senin için kurulmuş** ortamlarda öğretir. Doğru yol
budur.

---

## 7. Son söz

"Hacker olmak" dediğin şeyin değerli ve yasal hâli: **güvenlik uzmanı / etik
hacker** olmak. Aynı bilgiyi öğrenirsin, ama izinle ve koruma amacıyla
kullanırsın. Ben bu yolda sana seve seve yardım ederim — ağ temelinden başlayıp
kendi laboratuvarını kurmaya, sonra kendi projelerini sağlamlaştırmaya kadar.
Başkasının sistemine izinsiz girmek isteyen kısma ise yardım etmem; o seni
korur, kısıtlamak için değil.

Nereden başlayalım istersen söyle: "Linux temelini öğret", "nmap'i kendi VM'imde
göster", ya da "Juice Shop'u kuralım" — adım adım gideriz.
