# v1.8.54 · Kontrollü kurtarma ve tünel performansı

**Genel bakış → VPN sağlık takibi** veya **Ayarlar → VPN sağlık takibi** üzerinden yeni araçları açabilirsin. Panel güncellemesi müşteri atamalarını, hesap başına cihaz sınırlarını ve ana sunucunun mevcut bağlantı sınırını korur.

## Otomatik kurtarma

İlk kurulumda kapalıdır. **Kurtarmayı aç** seçeneğini onayladığında ana sunucunun zamanlayıcısı aşağıdaki koşulları denetler.

- En az iki yönetilen giriş gerekir. Tüm girişlerde hem dışarıdan hem de ana sunucuda art arda üç güncel TLS zaman aşımı görülmelidir. Açmadan önceki sonuçlar sayılmaz.
- WireGuard bağlantısı, yapılandırma, sertifika, servis kimliği ve yönlendirme bilgileri doğrulanır. Ana sunucu iki yerel adresten yeniden sınanır.
- Oturum sayısı ölçülemiyorsa veya bağlanma aşamasında bile bir oturum görülüyorsa otomatik işlem yapılmaz. Son kontrol müşteri işlemleri kilitliyken tekrarlanır.
- Tüm koşullar sağlanırsa yalnızca etkin ana VPN servisi için bir yeniden başlatma isteği verilir. Bu sırada yeni bağlantılar kısa süre bekleyebilir. Sunucunun tamamı, panel ve WireGuard yeniden başlatılmaz.
- Aynı kesintide tek istek verilir. Bir sonraki istek için en az bir saat geçmesi ve önceki arızadan sonra girişlerin tekrar sağlıklı ölçülmesi gerekir. Yeni müşteri atamaları için dış TLS kontrolü yine zorunludur.

Bu koruma, fiziksel sunucu kaybını veya panel zamanlayıcısının durmasını gideremez. Tek girişteki DNS, sertifika veya ağ sorunlarında önce o girişin teşhisini incele.

## Yedi günlük grafikler

Her tünel için son 168 saatlik zaman aralığında TLS süresini, hataları, trafik hızını ve paket kaybını inceleyebilirsin. Eski sürümde saklanan son 24 saatin TLS örnekleri ilk ölçümde aktarılır. Veri olmayan saatler boş kalır.

- Hız, giriş sunucusunun iki WireGuard sayaç ölçümü arasındaki gerçek veri akışıdır. Saatlik ortalama süreye göre ağırlıklandırılır. Müşterinin telefonundaki azami indirme hızı ayrıca ölçülmelidir.
- Ana sunucu yaklaşık dakikada bir kayıtlı tünel adreslerine beşer ICMP paketi gönderir. Aynı turda en fazla dört tünel ölçülür. Yanıt alınmazsa kayıp oranı bilinmiyor olarak gösterilir. Güvenlik duvarı yalnız kayıtlı WireGuard eşlerinden ana tünel adresine dönen, başlatılmış ölçümlere ait yanıtları kabul eder. Genel bir port açılmaz.
- Son 24 saatin uyarıları ve başarılı kontrol sayıları aynı ekrandadır. **Yenile** kayıtları okur. Yeni bir yük testi başlatmaz.

## Telegram ve geri yükleme hazırlığı

**Test mesajı gönder** yalnızca sağlık uyarıları açıkken onaylanan mevcut yedekleme sohbetine kısa bir deneme mesajı yollar. Telegram’ın kabul sonucu gösterilir. Bu işlem müşteri veya sunucu bilgisi içermez, uyarı sırasını ve otomatik yedek takvimini değiştirmez.

**Son yerel yedeği doğrula** en yeni şifreli `.ugbackup` dosyasını mevcut yedekleme anahtarıyla açar. Arşiv bütünlüğü, veritabanları, müşteri ayarları ve varsa WireGuard merkezi kimliği kontrol edilir. Başarıda şifreli dosyanın ayrı bir kopyası yalnızca root erişimiyle `/var/lib/ocserv-panel/backups/standby.ugbackup` konumuna kaydedilir. Bu kopya olağan arşiv temizliğinden etkilenmez. Bir doğrulama başarısız olursa önceki sağlam dosya korunur. İki düğmenin her biri dakikada bir kullanılabilir.

### Başka bir makinede kurtarma

1. Sunucudan ayrı bir yerde, doğrulanmış şifreli yedeği ve orijinal parolayı birbirinden ayrı sakla. Yerel kopya, aynı VPS kaybedildiğinde tek başına yeterli olmaz.
2. Otomatik WireGuard tünelleri kullanıyorsan orijinal merkez kimliğini de güvenli ve ayrı bir yerde koru. Merkezin özel anahtarı bu arşive dahil edilmez. Parolayı veya özel anahtarı sohbete gönderme.
3. Gerektiğinde eski makinenin devre dışı olduğunu doğrula. Uyumlu sürüm kurulu yedek VPS’te önce özgün WireGuard kimliğini ve tünel merkezini hazırla. Farklı bir merkez kimliğiyle geri yükleme durdurulur.
4. **Ayarlar** içindeki geri yükleme bölümünde şifreli dosyayı seçip orijinal parolayı kullan. Canlı veriler ancak geri yüklemeyi ayrıca onayladığında değişir. Geri yükleme VPN oturumlarını kesebilir. Yeni sunucunun adresini, DNS kayıtlarını, güvenlik duvarını ve tünellerini kontrol et. Girişlerin TLS doğrulamasını ve deneme hesabıyla bağlantıyı tamamla.

Bu sürüm ikinci VPS oluşturmaz veya trafiği otomatik olarak başka bir makineye yönlendirmez.

## Yalıtılmış kapasite testi

Yayın kontrolleri gerçek ocserv ve OpenConnect ile 100 farklı deneme hesabını aynı anda bağlı tutar. WireGuard üzerinden her DTLS oturumunda iki yönde veri taşındığını ve oturum kimliklerinin korunduğunu sınar. Testler ayrı Linux ağ ortamlarında çalışır. Canlı VPS’in bant genişliğini veya 100 müşterinin aynı anda alacağı hızı garanti etmez.
