"""
ALEX — Gemini Live araç (tool) tanımları
Windows masaüstü çekirdeği (main.py) kullanır.
"""

TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": "Windows'ta herhangi bir uygulamayı açar. Spotify, Chrome, Terminal, Dosya Gezgini, VS Code vb.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Uygulama adı (örn. 'Spotify', 'Chrome', 'Terminal')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "sys_info",
        "description": "Sistem bilgisi alır: pil durumu, CPU, RAM, disk, saat, tarih, ağ bağlantısı.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "battery | cpu | ram | disk | time | date | network | all"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_weather",
        "description": (
            "Anlik hava durumunu ozetler. Varsayilan konum Istanbul'dur. "
            "Kullanici hava durumunu, sicakligi veya yagmur durumunu sordugunda kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "location": {
                    "type": "STRING",
                    "description": "Sehir veya konum. Bos birakilirsa Istanbul kullanilir."
                }
            }
        }
    },
    {
        "name": "get_calendar_events",
        "description": (
            "Takvim (Google Calendar) etkinliklerini okur. "
            "Bugun, yarin, siradaki etkinlik veya yaklasan ajandayi ozetler. "
            "Kullanici toplanti, takvim, ajanda, etkinlik veya gunluk programini sordugunda kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": (
                        "today | tomorrow | next | agenda | week veya dogal dilde "
                        "'onumuzdeki 30 gun', '2 hafta', 'bu ay', 'gelecek ay'"
                    )
                },
                "limit": {
                    "type": "NUMBER",
                    "description": "Maksimum etkinlik sayisi"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "add_calendar_event",
        "description": (
            "Takvim (Google Calendar) servisine yeni etkinlik ekler. "
            "Kullanici toplanti, randevu, takvime ekleme veya etkinlik olusturma isterse kullan. "
            "Baslangic tarihini gercek tarih/saat olarak ver; bitis verilmezse varsayilan sure kullanilir."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {
                    "type": "STRING",
                    "description": "Etkinlik basligi. Ornek: 'Disci Randevusu'"
                },
                "start_iso": {
                    "type": "STRING",
                    "description": "Baslangic tarih/saat. ISO veya yyyy-MM-dd HH:mm formatinda."
                },
                "end_iso": {
                    "type": "STRING",
                    "description": "Bitis tarih/saat. Opsiyonel."
                },
                "location": {
                    "type": "STRING",
                    "description": "Etkinlik konumu. Opsiyonel."
                },
                "notes": {
                    "type": "STRING",
                    "description": "Etkinlik notlari. Opsiyonel."
                },
                "calendar_name": {
                    "type": "STRING",
                    "description": "Eklenecek takvim adi. Opsiyonel."
                },
                "all_day": {
                    "type": "BOOLEAN",
                    "description": "true ise tum gun etkinligi olusturur."
                }
            },
            "required": ["title", "start_iso"]
        }
    },
    {
        "name": "delete_calendar_event",
        "description": (
            "Takvim (Google Calendar) servisinden etkinlik siler. "
            "Kullanici bir toplantiyi, randevuyu veya takvim kaydini silmek istediginde kullan. "
            "Ayni ada birden fazla etkinlik varsa dogru kaydi bulmak icin baslangic tarihini gercek tarih/saat olarak ver."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {
                    "type": "STRING",
                    "description": "Silinecek etkinlik basligi. Ornek: 'Disci Randevusu'"
                },
                "start_iso": {
                    "type": "STRING",
                    "description": "Opsiyonel tarih/saat. Ayni isimli birden fazla etkinligi ayirt etmek icin kullan."
                },
                "calendar_name": {
                    "type": "STRING",
                    "description": "Opsiyonel takvim adi"
                },
                "delete_all_matches": {
                    "type": "BOOLEAN",
                    "description": "true ise eslesen tum etkinlikleri siler"
                }
            },
            "required": ["title"]
        }
    },
    {
        "name": "get_reminders",
        "description": (
            "ALEX'in kayıtlı hatırlatıcılarını listeler (bugün, yaklaşan, geciken, hepsi). "
            "Kullanıcı hatırlatıcılarını veya yapılacaklarını sorduğunda kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "today | upcoming | overdue | all | next"
                },
                "limit": {
                    "type": "NUMBER",
                    "description": "Maksimum animsatici sayisi"
                },
                "list_name": {
                    "type": "STRING",
                    "description": "Istenirse belirli bir animsatici listesi adi"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "add_reminder",
        "description": (
            "ALEX'e hatırlatıcı kurar; zamanı gelince ALEX sesli söyler. "
            "'20 dakika sonra hatırlat', 'yarın 9'da hatırlat' gibi isteklerde kullan. "
            "Göreli zamanı sistemdeki ŞU ANKİ ZAMAN'a göre hesaplayıp due_iso alanına yerel saatle ISO biçiminde yaz (örn. 2026-11-14T18:30)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {
                    "type": "STRING",
                    "description": "Animsatici basligi"
                },
                "in_minutes": {
                    "type": "NUMBER",
                    "description": "Göreli zaman için: kaç dakika sonra (örn. '2 dakika sonra' -> 2, '1 saat sonra' -> 60). Göreli isteklerde due_iso yerine BUNU kullan."
                },
                "due_iso": {
                    "type": "STRING",
                    "description": "Opsiyonel tarih/saat. Ornek: 2026-04-13T09:00 veya tum gun icin 2026-04-13"
                },
                "notes": {
                    "type": "STRING",
                    "description": "Opsiyonel not"
                },
                "list_name": {
                    "type": "STRING",
                    "description": "Opsiyonel animsatici listesi"
                },
                "priority": {
                    "type": "STRING",
                    "description": "low | medium | high"
                },
                "all_day": {
                    "type": "BOOLEAN",
                    "description": "Tum gun animsatici ise true"
                }
            },
            "required": ["title"]
        }
    },
    {
        "name": "browser_control",
        "description": "Tarayıcıda URL açar, kullanıcı AÇIKÇA 'Google'da ara' derse arama sayfası açar veya YouTube'da ilk sonucu oynatır. 'X hakkında araştır' gibi araştırma isteklerinde KULLANMA; onun için web_research kullan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "open_url | search | play_youtube"},
                "url":    {"type": "STRING", "description": "Açılacak URL (open_url için)"},
                "query":  {"type": "STRING", "description": "Arama sorgusu (search veya play_youtube için)"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "shell_run",
        "description": "Windows komut satırı (cmd.exe) komutu çalıştırır. Dosya işlemleri, sistem yönetimi.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "command": {
                    "type": "STRING",
                    "description": "Çalıştırılacak komut"
                },
                "allow_dangerous": {
                    "type": "BOOLEAN",
                    "description": "Riskli silme komutları için açık kullanıcı onayı alındıysa true"
                }
            },
            "required": ["command"]
        }
    },
    {
        "name": "toggle_webcam",
        "description": (
            "Gerçek zamanlı webcam akışını başlatır veya durdurur. "
            "Akış aktifken model sürekli kamera görüntüsü alır — 'bak', 'gör', 'göster', "
            "'kameraya bak', 'önümdekileri anlat', 'ne görüyorsun' gibi komutlarda 'start' kullan. "
            "'kamerayı kapat', 'artık bakma' gibi durumlarda 'stop' kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "start — akışı başlat  |  stop — akışı durdur"
                }
            },
            "required": ["action"]
        }
    },
    {
        "name": "play_media",
        "description": (
            "YouTube veya Spotify'da şarkı, müzik veya video açar. "
            "Kullanıcı belirli bir platform söylerse onu kullan. "
            "Belirtmezse uygun olanı dene. "
            "Kullanıcı 'çal', 'oynat', 'aç' diyorsa autoplay=true kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Şarkı, sanatçı, albüm veya video arama ifadesi"
                },
                "provider": {
                    "type": "STRING",
                    "description": "auto | youtube | spotify"
                },
                "autoplay": {
                    "type": "BOOLEAN",
                    "description": "true ise mümkünse doğrudan oynatır"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "ask_ai",
        "description": (
            "Başka bir yapay zekâ asistanına (Claude, ChatGPT veya Gemini) mesaj gönderir ve "
            "mümkünse cevabını okur. Kullanıcı 'Claude'a sor', 'ChatGPT'ye şunu yaz', "
            "'Gemini'ye sor', 'Claude'u aç ve ... de' gibi bir şey derse bunu kullan. "
            "Site ALEX'in kendi tarayıcı penceresinde açılır; ilk kullanımda kullanıcının "
            "o siteye bir kez giriş yapması gerekebilir."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "assistant": {
                    "type": "STRING",
                    "description": "Hangi asistan: claude | chatgpt | gemini"
                },
                "message": {
                    "type": "STRING",
                    "description": "Asistana gönderilecek mesaj/soru (kullanıcının istediği tam metin)"
                },
                "read_reply": {
                    "type": "BOOLEAN",
                    "description": "true ise gönderdikten sonra cevabı okumayı dener (varsayılan true)"
                },
                "conversation": {
                    "type": "STRING",
                    "description": "Belirli bir MEVCUT sohbeti aç (ör. 'Fısıltı'). Boşsa yeni sohbet açılır. Kullanıcı 'son kullanılanlardaki X sohbetini aç' derse buraya X yaz."
                }
            },
            "required": ["assistant", "message"]
        }
    },
    {
        "name": "open_instagram",
        "description": (
            "Kullanıcının Instagram hesabını açar. İki hesabı var: 'main' = normal/kendi "
            "hesabı (@sul1w77), 'private' = özel/priv/gizli hesabı. Her hesap kendi tarayıcı "
            "profilinde açılır (parola gerekmez). 'Instagram'ı aç' / 'kendi instagramıma gir' "
            "→ account='main'. 'Priv/özel/gizli instagramıma gir' → account='private'."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "account": {
                    "type": "STRING",
                    "description": "main | private"
                }
            },
            "required": ["account"]
        }
    },
    {
        "name": "get_clipboard",
        "description": (
            "Panodaki (kopyalanan) metni okur. Kullanıcı 'panodaki yazıyı çevir/düzelt', "
            "'kopyaladığımı İngilizceye çevir', 'şunu düzelt' gibi bir şey derse ÖNCE bununla "
            "panoyu oku, sonra kendin çevir/düzelt, sonra set_clipboard ile panoya geri koy."
        ),
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "set_clipboard",
        "description": (
            "Verilen metni panoya koyar (kullanıcı Ctrl+V ile yapıştırır). Genelde get_clipboard "
            "ile okuyup çevirdikten/düzelttikten sonra sonucu buraya yazarsın."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "text": {"type": "STRING", "description": "Panoya konacak metin (çeviri/düzeltilmiş hali)"}
        }, "required": ["text"]}
    },
    {
        "name": "run_project",
        "description": (
            "ALEX'in yaptığı projeyi ÇALIŞTIRIR ve çıktıyı/hatayı getirir. index.html varsa "
            "tarayıcıda açar; main.py/app.py varsa python ile çalıştırır; node projesi ise node ile. "
            "'Çalıştır', 'test et', 'projeyi aç çalıştır' gibi şeylerde kullan. Hata dönerse hatayı "
            "oku, update_file ile düzelt, tekrar run_project çağır (en fazla 3 kez)."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "path": {"type": "STRING", "description": "Proje klasörü (boşsa son proje)"},
            "command": {"type": "STRING", "description": "Özel çalıştırma komutu (opsiyonel)"}
        }}
    },
    {
        "name": "morning_brief",
        "description": (
            "Günaydın brifingi: saat/tarih + hava + bugünkü hatırlatmalar. 'Günaydın', "
            "'brifing ver', 'bugünü özetle', 'günüm nasıl' gibi şeylerde kullan. Sonucu sıcak "
            "bir dille sesli söyle."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "location": {"type": "STRING", "description": "Hava için şehir (opsiyonel, varsayılan Istanbul)"}
        }}
    },
    {
        "name": "set_brief_time",
        "description": (
            "Her sabah OTOMATİK günaydın brifingi saatini ayarlar. 'Her sabah 8'de brifing ver' "
            "→ time='08:00'. Kapatmak için time='kapat'. ALEX açık olduğu sürece o saatte otomatik brifing verir."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "time": {"type": "STRING", "description": "SS:DD (ör. 08:30) ya da 'kapat'"}
        }, "required": ["time"]}
    },
    {
        "name": "convert_currency",
        "description": (
            "Para birimi çevirir / güncel döviz kurunu verir (tarayıcı AÇMADAN, gerçek kurla). "
            "'24 dolar kaç som', 'euro kaç lira', 'dolar kuru ne' gibi her soruda BUNU kullan "
            "(web_research değil). from_currency ve to_currency'yi konuşma dilinden al (dolar, euro, som, lira...)."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "amount": {"type": "NUMBER", "description": "Miktar (ör. 24). Sadece kur soruluyorsa 1."},
            "from_currency": {"type": "STRING", "description": "Kaynak birim (dolar/usd, euro, som...)"},
            "to_currency": {"type": "STRING", "description": "Hedef birim (som/uzs, lira, euro...)"}
        }, "required": ["from_currency", "to_currency"]}
    },
    {
        "name": "add_exam",
        "description": (
            "Bir dersin SINAV tarihini kaydeder. 'Olasılık sınavı 20 Aralık', 'Matematik vizesi "
            "Cuma' gibi şeylerde kullan. date'i 'YYYY-AA-GG' biçiminde ver (tarihi sen hesapla)."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "course": {"type": "STRING", "description": "Ders adı"},
            "date": {"type": "STRING", "description": "YYYY-AA-GG (ör. 2026-12-20)"},
            "time": {"type": "STRING", "description": "Saat SS:DD (opsiyonel)"},
            "note": {"type": "STRING", "description": "Not (opsiyonel, ör. konular/yer)"}
        }, "required": ["course", "date"]}
    },
    {
        "name": "list_exams",
        "description": "Yaklaşan sınavları geri sayımla listeler ('X dersine 5 gün kaldı'). 'Sınavlarım ne zaman', 'yaklaşan sınavlar', 'kaç gün kaldı' gibi sorularda kullan.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "remove_exam",
        "description": "Kayıtlı bir sınavı listeden siler. 'X sınavını sil/kaldır' denince kullan.",
        "parameters": {"type": "OBJECT", "properties": {
            "course": {"type": "STRING", "description": "Ders adı"}
        }, "required": ["course"]}
    },
    {
        "name": "get_youtube_channel_report",
        "description": (
            "YouTube kanalinin public istatistiklerini ve son videolarin performansini raporlar. "
            "Kullanici kanal istatistiklerini, abone sayisini, son videolarini, buyume hizini "
            "veya YouTube analizini sordugunda kullan. Bu arac Studio yerine public YouTube Data API verisini kullanir."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": (
                        "Dogal dilde analiz istegi. Ornek: "
                        "'YouTube istatistiklerim nasil', 'son videolarimi analiz et', "
                        "'kanal buyumemi ozetle'"
                    )
                },
                "handle": {
                    "type": "STRING",
                    "description": (
                        "Opsiyonel kanal handle'i, kanal linki veya kanal ID'si. "
                        "Bos birakilirsa ayarlardaki youtube_channel_handle kullanilir."
                    )
                },
                "video_limit": {
                    "type": "NUMBER",
                    "description": "Analize dahil edilecek son video sayisi. Varsayilan 6."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "analyze_screen",
        "description": (
            "Aktif pencerenin ekran goruntusunu alip Gemini vision ile analiz eder. Internet arastirmasi icin KULLANMA (web_research kullan). "
            "Kullanici ekranda ne oldugunu, bir hatayi, gorunen metni, butonlari veya pencere icerigini sordugunda kullan. "
            "Bu surum yalnizca aktif pencereyi destekler."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Kullanicinin ekranla ilgili sorusu. Ornek: 'Bu hatayi oku', 'Ekranda ne var?'"
                },
                "target": {
                    "type": "STRING",
                    "description": "Su an sadece active_window desteklenir."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "save_memory",
        "description": "Kullanıcı hakkında önemli bilgiyi kalıcı belleğe kaydeder. İsim, tercihler, projeler vb. duyunca sessizce çağır.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": "identity | preferences | projects | notes"
                },
                "key":   {"type": "STRING", "description": "Kısa anahtar (örn. 'name')"},
                "value": {"type": "STRING", "description": "Değer (İngilizce)"}
            },
            "required": ["category", "key", "value"]
        }
    },
    {
        "name": "delete_memory",
        "description": (
            "Kalici hafizadaki bir kaydi siler. "
            "Kullanici 'bunu hafizandan kaldir', 'unut', 'sil' gibi bir sey derse kullan. "
            "Mumkunse category ve key ile sil; emin degilsen match_text ile ilgili kaydi bulup kaldir."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": "Kaydin kategorisi. Ornek: notes | identity | preferences | projects"
                },
                "key": {
                    "type": "STRING",
                    "description": "Silinecek anahtar. Ornek: claude_limit_refresh"
                },
                "match_text": {
                    "type": "STRING",
                    "description": "Kaydi bulmak icin kullanilacak dogal dil parcasi. Ornek: 'claude ai limit yenilenmesi'"
                }
            }
        }
    },
    {
        "name": "save_text_file",
        "description": (
            "Kullanıcının istediği metni gerçek Windows konumuna güvenli şekilde kaydeder. "
            "location=desktop veya location=documents desteklenir. "
            "Masaüstü/Belgeler istendiğinde bu aracı kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "filename": {
                    "type": "STRING",
                    "description": "Oluşturulacak dosya adı. Örn: test.txt"
                },
                "content": {
                    "type": "STRING",
                    "description": "Dosya içeriği"
                },
                "location": {
                    "type": "STRING",
                    "description": "desktop | documents"
                },
                "overwrite": {
                    "type": "BOOLEAN",
                    "description": "Varsayılan false. true ise varolan dosyanın üstüne yazar."
                }
            },
            "required": ["filename", "content", "location"]
        }
    },
    {
        "name": "verify_screen",
        "description": "Ekranın görüntüsünü alıp beklenen durumun görünüp görünmediğini kontrol eder (EVET/HAYIR + sebep). Bir işlemin sonucu verified=false geldiğinde veya kullanıcı 'oldu mu, açıldı mı, ekranda ne oldu' diye sorduğunda kullan. Örn: expectation='Chrome'da YouTube açık ve video oynuyor'.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"expectation": {"type": "STRING", "description": "Ekranda görünmesi beklenen durum, Türkçe kısa cümle"}},
            "required": ["expectation"]
        }
    },
    {
        "name": "cancel_reminder",
        "description": "Kurulu bir hatırlatıcıyı iptal eder/siler. 'X hatırlatıcısını iptal et' gibi isteklerde kullan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"title": {"type": "STRING", "description": "Hatırlatıcının başlığı (veya bir kısmı)"}},
            "required": ["title"]
        }
    },
    {
        "name": "notify_owner",
        "description": "Kullanıcının KENDİ telefonuna ALEX Telegram botundan bildirim/mesaj gönderir. 'Bana haber ver', 'iş bitince bana yaz' gibi isteklerde kullan. Başka birine mesaj göndermek için değil.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"message": {"type": "STRING", "description": "Kullanıcıya gönderilecek bildirim metni"}},
            "required": ["message"]
        }
    },
    {
        "name": "list_saved_contacts",
        "description": "ALEX'in hafızasına kaydedilmiş kişileri listeler (Telegram ve/veya WhatsApp). 'Telegram'da kimler kayıtlı?', 'kayıtlı kişilerimi göster' gibi sorularda kullan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "platform": {"type": "STRING", "enum": ["telegram", "whatsapp", "all"], "description": "Hangi platform; belirtilmezse all."}
            }
        }
    },
    {
        "name": "list_windows",
        "description": "List visible top-level windows and titles.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "window_control",
        "description": "Control an already-open window by title hint or hwnd: focus/minimize/maximize/restore/close. Use this for closing or managing existing apps (e.g. 'Chrome'u kapat').",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "focus|minimize|maximize|restore|close"},
                "hint": {"type": "STRING", "description": "Title hint or substring"},
                "hwnd": {"type": "NUMBER", "description": "Optional exact window handle"},
                "confirm": {"type": "BOOLEAN", "description": "Set true only when user explicitly confirms close/destructive action"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "system_volume",
        "description": "Windows system volume control. 'sesi yüzde X yap' -> set+value, 'sesi artır' -> increase, 'sesi azalt/kıs' -> decrease, 'sesi kapat/sessize al' -> mute, 'sessizden çıkar/sesi geri aç' -> unmute. Not for pausing music (use media_control).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "get|set|increase|decrease|mute|unmute|toggle (set_volume => set)"},
                "value": {"type": "NUMBER", "description": "For set: 0-100. For increase/decrease: step amount."}
            }
        }
    },
    {
        "name": "media_control",
        "description": "Control the music/video that is already playing (YouTube, Spotify...). 'şarkıyı durdur/duraklat' -> pause, 'devam ettir' -> resume, 'sonraki' -> next, 'önceki' -> previous. Not for opening a new song (play_media) and not for system volume (system_volume).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play|pause|resume|stop|next|previous|toggle"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "chrome_profiles",
        "description": "Discover Chrome executable and profiles on this machine.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "set_preferred_chrome_profile",
        "description": "Set preferred Chrome profile id for future research tasks.",
        "parameters": {"type": "OBJECT", "properties": {"profile_id": {"type": "STRING"}}, "required": ["profile_id"]}
    },
    {
        "name": "set_research_chrome_profile",
        "description": "Set preferred Chrome profile id specifically for web research tasks.",
        "parameters": {"type": "OBJECT", "properties": {"profile_id": {"type": "STRING"}}, "required": ["profile_id"]}
    },
    {
        "name": "configure_chrome_account_preferences",
        "description": "Map known Google account emails to Chrome profiles using safe Local State metadata and persist primary/research defaults.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "primary_email": {"type": "STRING", "description": "Default/general Google account email"},
                "research_email": {"type": "STRING", "description": "Research-preferred Google account email"}
            },
            "required": ["primary_email", "research_email"]
        }
    },
    {
        "name": "get_preferred_chrome_profile",
        "description": "Get the stored preferred Chrome profile id.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "clear_preferred_chrome_profile",
        "description": "Clear stored preferred Chrome profile.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "open_chrome_profile",
        "description": "Open or focus Chrome with selected profile (profile dir name).",
        "parameters": {"type": "OBJECT", "properties": {"profile_dir": {"type": "STRING"}}}
    },
    {
        "name": "chrome_search",
        "description": "Only opens a simple Google search page in Chrome (query in URL). Do not use for multi-source research or synthesis.",
        "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}, "profile_dir": {"type": "STRING"}}}
    },
    {
        "name": "web_research",
        "description": "Internet research + synthesis tool: collect multiple web sources, extract findings, and return a synthesized answer. Use this for requests like '... hakkında araştır'.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Research query text"},
                "max_sources": {"type": "NUMBER", "description": "Max number of sources to attempt"},
                "profile_dir": {"type": "STRING", "description": "Optional explicit Chrome profile id override for this request"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "send_whatsapp_message",
        "description": (
            "WhatsApp Desktop veya WhatsApp Web üzerinden mesaj taslağı açar veya mesajı gönderir. "
            "Kişi adı veya telefon numarasıyla çalışabilir. "
            "Kullanıcı alıcıyı doğal dilde söylediğinde (rehberde olmasa bile) bu aracı çağır ve recipient_name alanına aynen aktar. "
            "Telefon numarası verilmemişse kişi adını önce kayıtlı WhatsApp kişileri ve içe aktarılan telefon rehberinde ara. "
            "Kullanıcı 'gönder', 'yolla', 'ile', 'hemen gönder' gibi açık bir gönderme niyeti söylüyorsa "
            "ekstra onay istemeden send_now=true kullan. "
            "Yalnızca 'hazırla', 'taslak aç', 'yaz ama gönderme' diyorsa send_now=false kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "recipient_name": {
                    "type": "STRING",
                    "description": "Kişi adı. Örn: 'Anne', 'Ahmet', 'Ece'"
                },
                "recipient": {
                    "type": "STRING",
                    "description": "recipient_name alias"
                },
                "target": {
                    "type": "STRING",
                    "description": "recipient_name alias"
                },
                "contact": {
                    "type": "STRING",
                    "description": "recipient_name alias"
                },
                "phone_number": {
                    "type": "STRING",
                    "description": "Uluslararası telefon numarası. Örn: +905551112233"
                },
                "phone": {
                    "type": "STRING",
                    "description": "phone_number alias"
                },
                "message": {
                    "type": "STRING",
                    "description": "Gönderilecek mesaj içeriği"
                },
                "app_target": {
                    "type": "STRING",
                    "description": "desktop | web | auto. Varsayılan auto, tercihen desktop."
                },
                "send_now": {
                    "type": "BOOLEAN",
                    "description": "true ise sohbet açıldıktan sonra mesajı otomatik gönderir"
                },
                "confirm": {
                    "type": "BOOLEAN",
                    "description": "Sadece kullanıcı mesajın gönderilmesini AÇIKÇA onayladıktan sonra true yap."
                }
            },
            "required": ["message"]
        }
    },
    {
        "name": "save_whatsapp_contact",
        "description": (
            "Sık kullanılan bir WhatsApp kişisini adı ve telefon numarasıyla kalıcı belleğe kaydeder. "
            "Kullanıcı bir kişiyi 'annem', 'Ahmet', 'iş ortağım' gibi tekrar kullanılacak şekilde tanımladığında kullan."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "display_name": {
                    "type": "STRING",
                    "description": "Kaydedilecek kişi adı. Örn: 'Annem', 'Ahmet'"
                },
                "phone_number": {
                    "type": "STRING",
                    "description": "Uluslararası telefon numarası. Örn: +905551112233"
                },
                "aliases": {
                    "type": "STRING",
                    "description": "Virgülle ayrılmış alternatif hitaplar. Örn: 'anne, annem, mom'"
                }
            },
            "required": ["display_name", "phone_number"]
        }
    },
    {
        "name": "find_whatsapp_contact",
        "description": (
            "WhatsApp'ta bir kişiyi bulup sohbetini açmayı dener. "
            "Belirsiz isimlerde tahmin yapmaz; kişi doğrulanamazsa hata döner."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "recipient_name": {
                    "type": "STRING",
                    "description": "Aranacak kişi adı"
                },
                "phone_number": {
                    "type": "STRING",
                    "description": "Opsiyonel uluslararası telefon numarası"
                },
                "app_target": {
                    "type": "STRING",
                    "description": "desktop | web | auto"
                }
            }
        }
    },
    {
        "name": "save_telegram_contact",
        "description": (
            "Telegram için kişiyi merkezi hafızaya kaydeder. "
            "Aynı kişi zaten kayıtlıysa duplicate oluşturmaz, günceller. "
            "Sadece @username verildiyse yine bu aracı çağır; display_name boşsa username'den türetilebilir."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "display_name": {
                    "type": "STRING",
                    "description": "Kişi adı"
                },
                "username": {
                    "type": "STRING",
                    "description": "Telegram kullanıcı adı. Örn: @ahmet (opsiyonel)"
                },
                "phone_number": {
                    "type": "STRING",
                    "description": "Telefon numarası. Örn: +905551112233 (opsiyonel)"
                },
                "aliases": {
                    "type": "STRING",
                    "description": "Virgülle ayrılmış takma adlar"
                }
            }
        }
    },
    {
        "name": "find_telegram_contact",
        "description": (
            "Telegram'da kişiyi bulup sohbeti açmayı dener. "
            "Belirsizlikte tahmin etmez, açıklama ister."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "recipient_name": {
                    "type": "STRING",
                    "description": "Aranacak kişi adı"
                },
                "username": {
                    "type": "STRING",
                    "description": "Opsiyonel Telegram kullanıcı adı"
                }
            }
        }
    },
    {
        "name": "send_telegram_message",
        "description": "Telegram üzerinden mesajı taslak veya gönderim modunda işler. 'gönder' niyeti varsa send_now=true, aksi halde send_now=false.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "recipient_name": {"type": "STRING", "description": "Alıcı kişi adı"},
                "recipient": {"type": "STRING", "description": "recipient_name alias"},
                "target": {"type": "STRING", "description": "recipient_name alias"},
                "contact": {"type": "STRING", "description": "recipient_name alias"},
                "username": {"type": "STRING", "description": "Opsiyonel Telegram kullanıcı adı"},
                "handle": {"type": "STRING", "description": "username alias (örn: @example)"},
                "phone_number": {"type": "STRING", "description": "Kullanıcı adı bilinmiyorsa alıcının telefon numarası (örn: 05358674840). Telegram'da bu numarayla sohbet açılır."},
                "message": {"type": "STRING", "description": "Mesaj metni"},
                "send_now": {"type": "BOOLEAN", "description": "true ise göndermeyi dener, false ise taslak/sadece sohbet açma"},
                "confirm": {"type": "BOOLEAN", "description": "Sadece kullanıcı mesajın gönderilmesini AÇIKÇA onayladıktan sonra true yap."}
            },
            "required": ["message"]
        }
    },
]

# High-level coding agent tools (safe, restricted schemas)
TOOL_DECLARATIONS.extend([
            {
        "name": "file_action",
        "description": "Kullanıcının klasörlerinde (Masaüstü, Belgeler, İndirilenler) güvenli dosya işlemi yapar. 'Masaüstüne X klasörü oluştur', 'şu dosyayı şuraya taşı', 'bunu yeniden adlandır', 'kopyala', 'sil', 'klasörü aç' gibi isteklerde kullan. Sistem klasörlerine dokunmaz. Silme Geri Dönüşüm Kutusu'na atar ve önce onay ister. Metin dosyası OLUŞTURMAK için save_text_file kullan.",
        "parameters": {"type": "OBJECT", "properties": {
            "action": {"type": "STRING", "enum": ["make_folder", "rename", "move", "copy", "delete", "open_folder"], "description": "Yapılacak işlem"},
            "path": {"type": "STRING", "description": "Hedef dosya/klasör. 'masaüstü/...', 'belgeler/...', 'indirilenler/...' ile ya da tam yol."},
            "name": {"type": "STRING", "description": "make_folder için klasör adı; rename için yeni ad"},
            "destination": {"type": "STRING", "description": "move/copy için hedef klasör"},
            "confirm": {"type": "BOOLEAN", "description": "Sadece silmeyi kullanıcı AÇIKÇA onaylayınca true"}
        }, "required": ["action"]}
    },
    {
        "name": "find_files",
        "description": "Bilgisayarda dosya veya klasör arar (adına göre). 'X dosyasını bul', 'ödevim nerede', 'şu klasörü bul' gibi isteklerde kullan. Sistem ve program klasörlerini atlar.",
        "parameters": {"type": "OBJECT", "properties": {
            "query": {"type": "STRING", "description": "Aranacak dosya/klasör adı veya bir kısmı"},
            "location": {"type": "STRING", "description": "İsteğe bağlı: desktop, documents, downloads veya tam klasör yolu"},
            "limit": {"type": "NUMBER", "description": "En fazla sonuç (varsayılan 20)"}
        }, "required": ["query"]}
    },
    {
        "name": "system_map",
        "description": "Bilgisayarı tanır: sürücüler, boş alan, masaüstündeki/ev klasöründeki büyük klasörler ve kurulu programlar. 'Bilgisayarımda neler var', 'nerede ne var', 'ne kadar yerim kaldı', 'hangi programlar kurulu' gibi sorularda kullan.",
        "parameters": {"type": "OBJECT", "properties": {
            "scope": {"type": "STRING", "description": "summary (varsayılan)"},
            "refresh": {"type": "BOOLEAN", "description": "true ise önbelleği yok sayıp yeniden tara"}
        }}
    },
    {
        "name": "alex_health",
        "description": "ALEX'in kendi sağlığını kontrol eder: hangi modüller yükleniyor, eksik paket/ayar/ses var mı. 'Kendini kontrol et', 'her şey çalışıyor mu', 'ALEX sağlıklı mı', 'bir sorun var mı sende' gibi sorularda kullan.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "threat_scan",
        "description": "Bu bilgisayarda saldırı/tehdit BELİRTİLERİNİ tarar (SAVUNMA): başarısız oturum açma denemeleri, şüpheli dış bağlantılar, yeni başlangıç programları, Windows Defender tespitleri, yeni zamanlanmış görevler. 'Bana saldırı mı var', 'bilgisayarıma giren var mı', 'şüpheli bir şey var mı', 'hacklendim mi' gibi sorularda kullan. Bulguları güven seviyesiyle ve MITRE ATT&CK ipucuyla verir; kesin suçlama yapmaz.",
        "parameters": {"type": "OBJECT", "properties": {
            "hours": {"type": "NUMBER", "description": "Kaç saat geriye bakılsın (varsayılan 24)"}
        }}
    },
    {
        "name": "security_check",
        "description": "Bu bilgisayarın GÜVENLİK durumunu kontrol eder (savunma): Windows Defender, güvenlik duvarı, güncel virüs tanımları, dışarıya açık portlar, başlangıç programları. 'Bilgisayarım güvenli mi', 'güvenlik taraması yap', 'virüs koruması açık mı' gibi sorularda kullan.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "resource_report",
        "description": "En çok RAM kullanan uygulamaları, disk doluluğunu ve geçici dosya boyutunu gösterir. 'Bilgisayarım neden yavaş', 'RAM/bellek doluysa ne yapmalı', 'ne kadar yerim kaldı', 'hangi uygulama çok yer kaplıyor' gibi durumlarda kullan.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "clean_temp",
        "description": "Geçici (temp) dosyaları siler ve yer açar. Silme işlemi olduğu için önce kullanıcıya sorulur; kullanıcı onaylarsa confirm=true ile çağrılır.",
        "parameters": {"type": "OBJECT", "properties": {
            "confirm": {"type": "BOOLEAN", "description": "Sadece kullanıcı AÇIKÇA onaylayınca true"}
        }}
    },
    {
        "name": "list_projects",
        "description": "ALEX'in daha önce oluşturduğu projeleri listeler (ad, tarih, klasör). 'Hangi projelerim var', 'son projem neydi', 'projelerimi göster' gibi sorularda kullan. Son projeyi açmak için open_in_editor kullanılır.",
        "parameters": {"type": "OBJECT", "properties": {}}
    },
    {
        "name": "new_project",
        "description": "Yeni bir yazılım projesi için Masaüstü/ALEX_Projeler altında ayrı bir klasör oluşturur ve o klasörü aktif proje yapar. Kullanıcı 'bir proje yap / site yap / uygulama yap / program yaz' dediğinde İLK bunu çağır. Dönen project_dir yolunu sonraki create_file çağrılarında kök olarak kullan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Proje adı (örn. 'Hesap Makinesi')"},
                "request": {"type": "STRING", "description": "Kullanıcının projeyi anlatan isteği (kısa)"}
            },
            "required": ["name"]
        }
    },
    {
                "name": "create_file",
                "description": "Create a file inside the project workspace. Restricted to workspace paths.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "path": {"type": "STRING", "description": "Relative path inside workspace (e.g. agent_projects/foo/main.py)"},
                        "content": {"type": "STRING", "description": "File contents as a string"},
                        "allow_overwrite": {"type": "BOOLEAN", "description": "Explicitly allow overwrite of existing file"}
                    },
                    "required": ["path", "content"]
                }
            },
            {
                "name": "read_file",
                "description": "Read a file's contents from the workspace (read-only).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "path": {"type": "STRING", "description": "Relative path inside workspace"}
                    },
                    "required": ["path"]
                }
            },
            {
                "name": "update_file",
                "description": "Replace a file's contents inside the workspace. Creates a .bak backup before overwrite.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "path": {"type": "STRING"},
                        "content": {"type": "STRING"}
                    },
                    "required": ["path", "content"]
                }
            },
            {
                "name": "run_code",
                "description": "Run a project-specific verification command (e.g. python -m py_compile). Runs inside workspace when cwd provided.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "command": {"type": "STRING"},
                        "cwd": {"type": "STRING"},
                        "timeout": {"type": "NUMBER"}
                    },
                    "required": ["command"]
                }
            },
            {
                "name": "run_tests",
                "description": "Run test suite in a project folder (pytest).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "cwd": {"type": "STRING", "description": "Project folder to run tests in"},
                        "timeout": {"type": "NUMBER"}
                    }
                }
            },
            {
                "name": "open_in_editor",
                "description": "Open a specific file (optionally at line) in the user's editor (VS Code).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "path": {"type": "STRING"},
                        "line": {"type": "NUMBER"}
                    }
                }
            }
        ])

