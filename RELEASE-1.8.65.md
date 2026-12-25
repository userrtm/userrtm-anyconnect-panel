# v1.8.65 · iPhone bağlantı yardımı ve kontrollü ocserv geçişi

## Müşteri sayfası

iPhone ve iPad’de OneConnect kurulumu “Connecting…” aşamasında kalırsa kullanıcı aynı adres ve portla Cisco Secure Client kurulumuna geçebilir. Panel, aboneliğin o adrese erişim yetkisini yeniden kontrol eder. Özel bağlantıdaki sunucu veya port başka bir adresle değiştirilemez. Yardım bölümü Türkçe, Türkmence, Rusça ve İngilizce sunulur. Android’in mevcut uygulama seçimi korunur.

Bu seçenek, OneConnect’in yerel VPN motorunu değiştirmez. Telefonun ekranı kilitliyken bağlantının sürmesi ve video performansı gerçek ağda ayrıca denenmelidir.

## Paneli güncelleme

Panelin güncelleme bölümünden v1.8.65’i yükleyin. Panel güncellemesi mevcut ocserv paketini, portları ve WireGuard yapılandırmasını korur. Aşağıdaki bakım komutları ayrı çalışır. Ana VPN servisini değiştirmek istemiyorsanız burada durun.

## Yalnız ana sunucuda isteğe bağlı ocserv bakımı

Ubuntu ve systemd üzerinde paketle gelen `/usr/sbin/ocserv` 1.3.0, v1.8.65 paneli ve en az beş yapılandırılmış yerel giriş için tasarlandı. Giriş VPS’lerinde çalıştırmayın. Özel servisler, soketle başlatma veya yerel araç çakışmaları varsa geçişi durdurur. Kurulum komutları için yayımlanan v1.8.65 kaynak paketini inceleyerek yalnız root’un yazabildiği bir dizine çıkarın. Aşağıda komutların o dizinden çalıştırıldığı varsayılır.

1. `sudo bash scripts/install-core.sh --ocserv-dependencies` gerekli paketleri listeler. Eksik derleme araçlarını bakım planınıza göre kurun. Betik paket yöneticisiyle otomatik güncelleme yapmaz.
2. `sudo bash scripts/install-core.sh --ocserv-prepare` kaynak arşivinin SHA-256 değerini denetler. Geçici, ayrıcalıksız ve ağsız derlemeden çıkan araçları `/opt/userrtm-ocserv/1.6.1` altında hazırlar. Çalışan servisi değiştirmez.
3. `sudo bash scripts/install-core.sh --ocserv-check` iki sürümün yapılandırmasını, canlı işlem kimliğini, TCP ve UDP dinleyicilerini, WireGuard eşlerinin adreslerini ve ana sunucunun her giriş adı için sunduğu sertifikayı denetler. Bu yerel test, operatör hattını ve dışarıdan oturum açmayı ölçmez.
4. Bakım penceresi açın. Mevcut oturumların bitmesini bekleyin ve bağımsız konsol erişimini doğrulayın. `sudo bash scripts/install-core.sh --ocserv-trial` oturumları yedekten önce ve hemen sonra kontrol eder. Oturum saptarsa geçişi başlatmaz. Son kontrolden sonra gelen bağlantılar ve deneme sırasında açılan oturumlar yeniden başlatmada kesilebilir.
5. On dakikalık pencere, geri dönüş zamanlayıcısının kurulmasıyla başlar. Farklı bir terminalde `sudo bash scripts/install-core.sh --ocserv-status` ile durumu okuyun. iPhone ve Android ile giriş, trafik, ekran kilidi, tekrar bağlantı ve video oynatmayı sınayın. OneConnect kullanılıyorsa ayrıca deneyin. Süre içinde tüm sonuçlar uygunsa `sudo bash scripts/install-core.sh --ocserv-confirm` ile onaylayın.
6. Başlangıç denetimi başarısız olursa hemen, süre içinde onay gelmezse zamanlayıcı üzerinden 1.3.0’a dönüş denenir. `sudo bash scripts/install-core.sh --ocserv-rollback` elle geri döner. Onaydan sonra elle dönüş için çalışan oturumların kapanmasını bekleyin. `restored` eski servisin denetimden geçtiğini gösterir. `restored-unverified` görünürse `--ocserv-check` eski servisi tekrar başlatmadan yeniden sınar.

Deneme sırasında sunucuyu yeniden başlatmayın, paketleri, ağ ayarlarını veya VPN yapılandırmasını değiştirmeyin. Geçici systemd zamanlayıcısı SSH kapansa da çalışır, makine yeniden başlatılırsa kaybolur. Beklenmedik bir yapılandırma değişikliği varsa otomatik geri dönüş o dosyanın üzerine yazmaz. Bu durumda bağımsız konsoldan kayıtları ve yedeği inceleyin.

Yedekler yalnız root’un erişebildiği `/var/lib/userrtm-ocserv-transition/` dizinindedir. Müşteri arşivi, yapılandırma, sertifikalar, eski çalıştırılabilir dosyalar, panel dosyaları, servis ve WireGuard ayarları hassas veri içerir. Bunlar yerel dosya yedeğidir. Makine arızasına karşı ayrıca şifreli dış yedek saklayın. Geri dönüş, müşteri verilerini eski tarihe döndürmeden önceki ocserv yapılandırmasını ve paketle gelen programları yeniden etkinleştirir.

## Doğrulama kapsamı

GitHub’ın geçici Linux makinelerinde beş WireGuard girişi, sanal sunucu sertifikaları, örnek mobil HTTPS giriş formu, kullanıcı limitleri, yeniden bağlantı, TCP, DTLS ve 100 eşzamanlı oturum sınanır. Ayrı systemd denemesi 1.3.0 → 1.6.1 → 1.3.0 geçişini ve zamanlayıcıyı sınar. Testler gerçek müşteri trafiği, fiziksel telefon veya canlı video hizmeti kullanmaz.
