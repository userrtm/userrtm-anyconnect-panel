# UserrTM AnyConnect Panel v1.8.47

## Yeni VPN bağlantısı beklemede kalırsa

1. Ana panelde **VPN sunucuları** bölümünü açın. Sorunlu tünelin kartında **Yeniden kontrol et** seçeneğine basın. Kontrol mevcut oturumları kesmez.
2. Dış TLS zaman aşımı tekrarlanırsa kart, ana sunucuda TCP bağlantısının kurulamadığını veya TCP açıldığı hâlde TLS yanıtının geciktiğini ayrı ayrı gösterir. Yerel sertifika doğrulandıysa dış giriş yolunu kontrol edin.
3. WireGuard bağlıyken yerel zaman aşımı da tekrarlanırsa **Ana VPN servisini yeniden başlat** seçeneği görünür. **Onay verirseniz ana sunucuya bağlı tüm tünellerdeki müşterilerin VPN oturumları kesilebilir.** Uygun bir zamanda kullanın.
4. Panel, işlemden önce yapılandırmayı ve tünel kaydını kontrol eder. Aynı alan adını hem tünel adresinde hem de yerel döngü adresinde sınar. İki kontrol de zaman aşımına uğramazsa yeniden başlatmayı atlar. Aynı sunucuda beş dakika içinde ikinci bir yeniden başlatma isteği göndermez.
5. İşlem beklemede kalırsa **Yeniden kontrol et** ile sonucu alın. Yeni müşteri ataması için dış bağlantının doğrulanması gerekir. Telefonda mevcut profille bağlantıyı tekrar deneyin.

## Bağlantı yükü

- Doğrulanmış ve değişmeyen girişlerde otomatik dış TLS kontrolleri en az 45 saniye arayla yapılır. Giriş, sertifika, servis veya tünel değişirse kontrol öne alınır. İlk hata sonraki turda yeniden sınanır. Manuel kontrol ayrı çalışır.
- Ortak cihaz sınırı denetiminde aynı işlem için oturum listesi bir kez okunur. Yanıt gecikirse mevcut izinler korunur. Cihaz sınırları değişmez.
- Ayrı komut satırı aracı eski panel sürümlerindeki yerel zaman aşımını yeniden sınar. Bu araç güncelleme sırasında çalışmaz.

## Ana paneli güncelleme

**Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Giriş VPS’lerini yeniden kurmaya veya yeni müşteri profili dağıtmaya gerek yoktur. Güncelleme müşteri kayıtlarını, DNS, MTU ve WireGuard ayarlarını korur. Bağlantı kurtarma işlemi için ayrıca onay gerekir.

Önceki sürüme dönmek için **Ayarlar → Panel sürümleri ve geri alma** bölümünü kullanabilirsiniz.
