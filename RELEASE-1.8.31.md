# UserrTM AnyConnect Panel v1.8.31

Bu bir yayın adayıdır. Gerçek Telegram teslimatı ve mobil VPN kabulü doğrulanmadan kararlı sürüm etiketi verilmemelidir. Eski #38 ve #42 dallarını tekrar birleştirmek gerekmez. Birleştirme adayı #44’tür.

## İlk yükseltme

1. Yalıtılmış bir Ubuntu test sunucusunda v1.8.30 ile başlayın. Gerçek müşterilerin bağlantılarını, anahtarlarını ve Telegram hedeflerini test ortamına taşımayın. VPN TCP/UDP 443 ve panel TCP 8443 dinleyicilerini, servislerin açık veya kapalı durumunu, sertifikaları, müşteri sayılarını ve node sayaçlarını kaydedin.
2. Mevcut sistemin bağımsız, geri açılması denenmiş bir kopyasını alın. Özellikle WireGuard özel anahtarlarını ve node disklerini kapsadığını doğrulayın. Panel ZIP’i tüm VPS'in görüntüsü değildir.
3. **İlk geçişi v1.8.30 düğmesiyle yapmayın.** O sürümün güncelleyicisi yalnız yazılım arşivi oluşturur ve özel MTU ayarını değiştirebilir. Testi geçen 40 haneli commit kimliğini aşağıdaki komuta yerleştirin. Ubuntu’da root Bash kabuğunda çalıştırın.

```bash
ref=ONAYLANAN_COMMIT_SHA; USERRTM_INSTALL_REF="$ref" bash <(curl -fsSL "https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel/$ref/install.sh") --panel
```

4. Güncelleyici müşteri verilerini `/var/lib/ocserv-panel/backups/userrtm-panel-pre-update-*.zip` ve yazılımı `/etc/ocserv/userrtm-panel-update-backup-*.tar.gz` altında kaydeder. Yazılan dosyaları yeniden okuyup doğrular. ZIP’lerin son 30 kopyası yerelde tutulur. Harici kopyayı ayrı saklayın.
5. Panel, VPN, NAT ve yedekleme zamanlayıcısının önceki durumlarını, portları ve özel DNS/MTU değerlerini karşılaştırın. Panel açıksa HTTPS üzerinden çalışan sürüm, yapılandırılmış sertifika ve yönetici tablosu kontrol edilir. Kapatılmış bir panel için otomatik HTTPS kontrolü yapılmaz.
6. Ana panelden sonra önce bir test node’unu, ardından diğer node’ları ve gateway yazılımını aynı sürüme getirin. Adayı test ederken aynı komutta ilgili sunucu için `--panel` yerine `--node` veya `--gateway` kullanın. Web üzerinden node güncellemesi yalnız ana dalda yayımlanan sürümü indirir. Özel trafik betikleri korunur. Eksik yönetilen betikler doğrulama sonrası eklenebilir.

## Geri dönüş

- Yükseltme hatasında uygulanan dosya değişiklikleri geri alınır. Başlangıçta çalışan panel için HTTPS doğrulaması tekrar edilir. Otomatik dönüş de başarısız olursa yeni bir kurulum başlatmadan hata mesajındaki arşivi ve servis günlüklerini inceleyin.
- Çalışan panelden **Ayarlar → Sürüm geri alma** bölümünde önceki sürümü seçin. Terminalden `sudo python3 -I /opt/ocserv-panel/update_panel.py --list-snapshots` ile kimlikleri görüntüleyin ve doğru kayda `sudo python3 -I /opt/ocserv-panel/update_panel.py --rollback KIMLIK` uygulayın. Yazılım geri alma müşteri verilerini önceki zamana döndürmez.
- Müşteri verisi için **Ayarlar → Telegram yedekleme ve geri yükleme** altında güvenilir ZIP seçin ve işlemi onaylayın. Yükleme VPN oturumlarını kesebilir. Panel anahtarı değişirse tekrar giriş gerekebilir. Başarısız geri yüklemede otomatik geri alma önceki verileri ve servis durumlarını geri getirmeyi dener.
- Eski ana panel sürümleri yeni node raporlarını ayırmaz. Veri geri yüklemesinden sonra eski yazılıma dönüş gerekiyorsa önce node eşitlemesini izole edin. Ana panel, node ve gateway kopyalarını aynı zamana döndürüp sayaçları tekrar karşılaştırın.

## İşletim notları

- Telegram ZIP’i şifrelenmemiştir. İçinde yapılandırma, müşteri kimlik bilgileri ve özel anahtarlar bulunabilir. Yalnızca kontrolünüzdeki özel sohbete gönderin. Bot tokenı ZIP’e dahil edilmez. Arşivdeki SHA-256 değerleri içeriğin bozulduğunu tespit eder. Dosyanın kaynağını ayrıca doğrulayın.
- Zamanlayıcı saatlik kontrol yapar. Son başarılı gönderimden itibaren seçilen aralık dolduğunda gönderir. Manuel gönderim otomatik ayar kapalıyken de çalışır. Dosya sınırları yüklemede 48 MiB, açılmış tek dosyada 64 MiB ve toplamda 160 MiB’dir.
- Aynı kullanıcı adının yeniden açılması yeni bir hesap sayılır. Geri yüklenen node sayaçları korunur. Güncel node önce eski oturumları kapatır, dolu trafik veritabanının son kopyasını `/etc/ocserv-node/traffic-before-restore.db` altında tutar ve yeni sayaçları başlatır. Bu kopya otomatik toplanmaz. Eski node yazılımında etkilenmiş hesapların trafik bilgisi güncelleme bekler.
- Oturum sınırı 1–10’dur. Her VPN sunucusu kendi sınırını anında uygular. Sunucular arasındaki toplam sınır varsayılan beş dakikalık süre kontrolünde uygulanır. Bütün node’lar güncel ve oturum kimlikleri doğrulanmış olmalıdır. Eksik rapor, çevrimdışı node, çok yeni oturum veya sınırda eşit başlangıç zamanı varsa yanlış bağlantıyı kesmemek için işlem ertelenir. Anlık küresel sınır garantisi yoktur.
- Parolası bulunmayan müşteri geri yüklemede kapalı kalır. Parolasını yeniden belirleyip açın. Kurulum tarayıcısının eski, hesaba bağlanamayan cihaz bildirimleri yeni rapora kadar gizlenir.
- Otomatik gateway domain değişiminde kayıt kimliği ve WireGuard eşi korunur. Önce yeni DNS kaydını aynı IP’ye yönlendirin. **VPN tüneli → Gateway domainini değiştir** ile değişikliği başlatın. Eski adres doğrulama bitene dek yayımlanır. Sertifika kurulumu ve vhost değişimleri VPN’i yeniden başlatabilir. Geçişten sonra önceden içe aktarılmış profilleri yenileyin. Başka VPS’e geçişte arşivin kullandığı WireGuard hub kimliği yerelde yoksa geri yükleme başlamaz.

## Saha kabulü

- Özel test sohbetine otomatik ayar kapalıyken elle ZIP gönderin. İndirilen kopyayı test sunucusuna geri yükleyin. 5, 10 ve 24 saatlik ayrı zamanlamaların gerçek teslimatını doğrulayın.
- Android ve iPhone ile ana adres, gateway ve iki node üzerinde giriş, VPN kapatıp açma, uyku sonrası dönüş, ağ değişimi ve uzun aktarımı deneyin. Telefonda görünen model, DTLS durumu, kopyalanan bağlantı ve QR profilini doğrulayın.
- Aynı modelden iki telefon ve toplam on oturumla sayaçları karşılaştırın. On birinci bağlantı davranışını, süre bitimini ve hesap silip aynı adla açmayı kontrol edin. Node çevrimdışıyken yedek yükleyin ve tekrar bağlandığında eski baytların eklenmediğini doğrulayın.
- Test VPS’ini yeniden başlatın. WireGuard el sıkışması, iki yönlü UDP 443, DNS, MTU ve Android–iPhone WhatsApp sesli aramasını kontrol edin. Müşteri ortamına geçişten önce harici kopyadan dönüşün ve kapalı servislerin korunduğunun kaydını tutun.
