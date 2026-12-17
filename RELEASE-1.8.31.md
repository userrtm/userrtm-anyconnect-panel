# UserrTM AnyConnect Panel v1.8.31

Bu kılavuz [PR #44](https://github.com/userrtm/userrtm-anyconnect-panel/pull/44) için hazırlandı. PR, v1.8.30 bağlantı ayarlarını, #38 cihaz bilgilerini ve #42 yedekleme özelliklerini bir araya getirir. #38 ve #42’yi ayrıca uygulamayın. Kararlı sürüm etiketi henüz oluşturulmadı.

## Test kurulumu ve ilk yükseltme

1. **İlk geçişi v1.8.30 düğmesiyle yapmayın.** O sürümün güncelleyicisi yalnızca yazılımı arşivler ve özel MTU ayarını değiştirebilir. v1.8.31 paketi, bu eski yolu dosyalara yazmadan önce durdurur. PR açıklamasındaki sabit commitli komutu önce yalıtılmış bir Ubuntu test VPS’inde deneyin. Müşteri anahtarlarını, verilerini ve gerçek mesaj hedeflerini test sunucusuna taşımayın.
2. Sunucuların aynı zamana ait harici disk yedeklerini alın. Ana sunucu, gateway ve node kopyalarını ayrı bir ortamda geri açarak sınayın. WireGuard özel anahtarlarını, sertifikaları, veritabanlarını ve panel anahtarını bu kopyada doğrulayın. Panel yedeği tek başına bütün sunucuyu kurtarmaz.
3. Mevcut müşteri ve oturum sayılarını, DNS ve MTU değerlerini, çalışan ve kapalı servisleri kaydedin. VPN varsayılan olarak TCP ve UDP 443, panel HTTPS 8443 kullanır. Yeni kurulumda VPN ve sabit profil alan adlarını hazırlayın. Sertifika doğrulaması için gereken TCP 80 erişimini kontrol edin.
4. İlk olarak ana paneli, ardından bir deneme node’unu, sonra diğer node’ları ve gateway’i aynı sürüme alın. Her geçişten sonra kontrol listesini tamamlayın. Her sunucuda yalnızca kendi rolünü kullanın. Node güncellemesinde son seçenek `--node`, gateway için `--gateway` olur. Panelin çevrimiçi node güncellemesi ana dalı kullanır.
5. Bağımlılık kontrolü sistem Python’unda AES-GCM, HKDF ve scrypt desteğini sınar. Gerekirse Ubuntu’nun `python3-cryptography` paketini kurar. Eksik mevcut panel tespit edilirse yeni kurulum engellenir.

**Etiket yayımlandıktan sonra** Ubuntu’da root Bash kabuğunda ana panel kurulumu veya yükseltme için tek satır aşağıdadır. Aday testi için PR açıklamasındaki commitli karşılığını kullanın.

```bash
ref=v1.8.31; USERRTM_INSTALL_REF="$ref" bash <(curl -fsSL "https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel/$ref/install.sh") --panel
```

Güncelleyici önce müşteri verilerini `/var/lib/ocserv-panel/backups/userrtm-panel-pre-update-*.zip` ve yazılımı `/etc/ocserv/userrtm-panel-update-backup-*.tar.gz` altında kaydeder. Dosyalar tekrar okunup doğrulanır. Bu yerel emniyet kopyaları şifrelenmemiştir. Yalnızca root erişimiyle koruyun. Hassas arşivleri sohbete veya herkese açık bir bağlantıya yüklemeyin.

### Yükseltmeden önce ve sonra

Aşağıdaki kontroller ana panelde salt okunurdur. Çıktılarda özel ağ ve istemci bilgileri bulunabilir.

```bash
cat /opt/ocserv-panel/VERSION
sudo systemctl is-active ocserv.service ocserv-panel.service ocserv-nat.service userrtm-panel-backup.timer
sudo ss -lntup 'sport = :443 or sport = :8443'
sudo grep -E '^[[:space:]]*(mtu|dns|tcp-port|udp-port)[[:space:]]*=' /etc/ocserv/ocserv.conf
sudo ocserv -t -c /etc/ocserv/ocserv.conf
sudo wg show interfaces
sudo python3 -I /opt/ocserv-panel/update_panel.py --list-snapshots
```

WireGuard yalnızca tünel kuruluysa beklenir. İsteğe bağlı kapalı servisler kapalı kalmalıdır. Başlangıçta çalışan panel için HTTPS yanıtı, çalışan sürüm, tanımlı TLS sertifikası ve yönetici tablosuna erişim denetlenir. Başlangıçta kapalı panelde otomatik HTTPS testi yapılmaz. Hesap silmeden, test hesabıyla giriş ve tekrar bağlantıyı deneyin. Müşteri sayıları, sertifika kimliği, WireGuard eşleri ve node sayaçları beklenenden farklıysa diğer sunuculara geçmeyin.

## Şifreli Telegram yedeği

1. Paneli HTTPS ile açın. **Ayarlar → Telegram yedekleme ve geri yükleme** bölümünde yalnızca kontrolünüzdeki özel test sohbetinin bot bilgilerini kullanın. Mevcut bot ve hedef, başarılı yükseltmede korunur.
2. 16–256 karakter uzunluğunda benzersiz bir yedek parolası girin ve doğrulayın. Başında ve sonunda boşluk bulunmasın. Ayrı bir parola yöneticisinde saklayın. **Parola kaydedilene kadar eski otomatik program gönderim yapmaz.** Şifrelenmemiş Telegram gönderimine otomatik geçiş yoktur.
3. Otomatik gönderimi kapalı bırakıp elle gönderin. Telegram’dan `.ugbackup` dosyasını indirin. Yalıtılmış test panelinde açmayı ve geri yüklemeyi doğrulayın. Ardından 5, 10 veya 24 saati seçin. Zamanlayıcı saatlik kontrol yapar. Son başarılı gönderimden itibaren süre dolduğunda çalışır.
4. Yedek parolasını değiştirdikten sonra eski dosyalar için eski parolayı saklayın. Yeni sunucuda dosyanın oluşturulduğu tarihteki parola gerekir. Parola ve yerel anahtar kaybolursa şifreli yedek açılamaz.

Dosya biçimi scrypt ile türetilen anahtarı, dosya başına HKDF-SHA256 ve AES-256-GCM ile kullanır. Arşiv başlığı ve içerik birlikte doğrulanır. Otomatik gönderim için türetilen anahtar ve bot bilgileri sunucuda root erişimli ayarlarda tutulur. Parola ve Telegram ayarları arşive eklenmez. Sunucunun tamamına erişebilen bir yönetici yerel anahtara da erişebilir.

### Veri geri yükleme

- Güvenilir `.ugbackup` dosyasını seçin. Gerekirse eski yedek parolasını girin. Eski `.zip` arşivleri de desteklenir. Bunlarda kaynak doğrulaması yoktur. Yalnızca bizzat aldığınız ve sakladığınız eski dosyaları kullanın.
- Yanlış parola veya değiştirilmiş dosya, servis durdurulmadan reddedilir. İç ZIP en fazla 48 MiB, açılmış tek dosya 64 MiB ve toplam veri 160 MiB olabilir. JSON, SQLite, WAL, kullanıcı ve node kayıtları ayrıca kontrol edilir.
- Müşteri, parola, cihaz ve trafik kayıtları arşivdeki duruma döner. Oturumlar kesilebilir ve panel anahtarı değişirse tekrar giriş gerekebilir. Geri yüklemenin kendisi başarısız olursa önceki veriler ve servis durumları otomatik geri alınmaya çalışılır.
- Hub kimliği eşleşmeyen bir sunucuya WireGuard yedeğini zorlamayın. Eksik parolalı müşteriler kapalı kalır. Parolasını yeniden belirleyip açın.
- Geri yüklenen node toplamları korunur. Güncel node, eski oturumları temizler ve önceki trafik veritabanını `/etc/ocserv-node/traffic-before-restore.db` altında saklar. Bu kopya otomatik toplanmaz. Güncellenmeyen node’ların etkilenen hesaplara ait raporları bekletilir.

## Müşteri ve cihaz yönetimi

**Müşteriler** ekranında hesabı oluşturun, süre veya takvim tarihini seçin ve cihaz sınırını 1–10 arasında belirleyin. Durdurma, etkinleştirme ve süre uzatma işlemlerinden sonra durumu kontrol edin. Süresi biten hesapların oturumları periyodik denetimde kapatılır. Zorla silme için onayları ve kullanıcı adını kontrol edin. Silinen adın yeniden açılması yeni hesap kabul edilir.

- Aynı modeldeki iki oturum ayrı sayılır. Model bilgisi yalnızca istemci bildirirse gösterilir. Sınır eşzamanlı VPN oturumları için geçerlidir. Fiziksel telefonların benzersiz kimliği doğrulanmaz.
- Tek sunucu yerel ocserv sınırını kullanır. Çok sunuculu yapıda **ana sunucu ve tüm node’lar güncel olmalı ve yönetilen bağlantı betikleri etkin olmalıdır**. Yeni girişler ana panelde aynı kilit altında değerlendirilir. Eski sürümler ve özel bağlantı betikleri geçiş tamamlanana kadar tam ortak sınır sağlayamaz.
- Merkezi onay alınamazsa bu özelliği etkinleştirmiş node yeni bağlantıyı reddeder. Kaybolan çıkış bildirimi için geçerli tam oturum raporu beklenir. Bu sırada bir yer geçici olarak dolu görünebilir. Uzun panel kesintilerinde mevcut node hesap yetkileri de zaman aşımına uğrayabilir. Panel HTTPS erişimini ve node senkronizasyonunu kontrol edin.
- Müşterinin kişisel bağlantısını ve QR kodunu özel olarak paylaşın. XML profilinde ilk kayıt **UserrTM Servers** olarak görünür. Sabit abonelik adresini değiştirmeden önce mevcut profil bağlantılarını kontrol edin.

## Gateway alan adını değiştirme

Önce yeni DNS kaydını mevcut gateway IP’sine yönlendirin. Eski DNS kaydını ve sertifikasını yerinde tutun. **VPN tüneli → Gateway domainini değiştir** üzerinden işlemi başlatın. Bekleyen değişiklik iptal edilebilir. Yeni sertifika ve erişim doğrulanmadan yeni adresi müşterilere dağıtmayın.

Yeni adı ve önceden açık bir oturumu birlikte kontrol edin. Otomatik geçişte müşteri kayıtları, WireGuard kimliği ve mevcut bağlantılar korunur. Eski ad profilden çıkarılsa bile çalışan servis onu bir sonraki normal açılışa kadar kabul edebilir. Eski anahtar dosyalarını erken silmeyin. Ana sertifikanın özel anahtarını elle değiştirmek gerekiyorsa ayrı bir bakım aralığı planlayın. Daha önce telefona aktarılmış profilleri yenileyin.

## Acil geri dönüş

**Ana panelde**, son doğrulanmış yazılım kopyasına dönmek için aşağıdaki komutu kullanın. İnternet, çalışan panel veya panel içindeki güncelleme dosyası gerekmez. Bu komut test VPS’inde önceden denenmelidir.

```bash
sudo /usr/local/sbin/userrtm-panel-recover --recover
```

- Komut son yükseltme öncesi kaydın SHA-256 değerini doğrular. Önceden çalışan panel için HTTPS sağlığını tekrar kontrol eder. Yazılım geri alma müşteri veritabanını geçmişe döndürmez. Veri geri yüklemesi ayrı işlemdir.
- Çalışan panelde **Ayarlar → Sürüm geri alma** ile kayıt seçilebilir. Daha önce kaydedilmiş dosyaları görmek için `sudo python3 -I /opt/ocserv-panel/update_panel.py --list-snapshots` kullanın.
- Eski sürümde açık metin gönderilmesini önlemek için Telegram ayarları `/var/lib/userrtm-panel-recovery/` altında korunur. Eski yardımcıyla yeniden gönderim açmayın. Güncel kurucuyla yükselttikten sonra ayarları ve deneme gönderimini doğrulayın.
- Ana panelin geri alınması node ve gateway yazılımlarını geri almaz. Eski panel ortak oturum ve yeni trafik kayıtlarını ayıramayabilir. Veri yüklemesi sonrası eski sürüme dönüşte node eşitlemesini izole edin. Gerektiğinde ana panel, gateway ve node sistem kopyalarını tutarlı bir zamana döndürün.
- Komut eksikse veya doğrulama başarısızsa yeni kurulumla mevcut verilerin üzerine yazmayın. Harici kopyayı kullanın. Tanı için `sudo journalctl -u ocserv-panel -u ocserv --since '-15 min' --no-pager` komutuyla son olayları inceleyin. Günlükleri paylaşmadan önce müşteri bilgilerini temizleyin.

## Saha kabulü

Özel Telegram sohbetinde elle ve zamanlı gönderimi, yeni sunucuda geri yüklemeyi ve bir node çevrimdışıyken eski sayaçların ayrılmasını doğrulayın. Android ve iPhone üzerinde ana adresle ve gateway ile giriş, kapatıp açma, uyku, Wi-Fi ve mobil veri arasında geçiş, cihaz modeli, QR ve WhatsApp sesli araması sınanmalıdır. Uzun süreli saha gözleminde bağlantı açık görünürken veri akışının devam ettiğini ayrıca kontrol edin. Üretime geçiş için müşteri sistemlerine ait harici kopyaların kurtarma denemesini kayda alın.
