# v1.8.52 · Ana VPN sunucusunun ortak bağlantı sınırı

Aynı ana sunucuyu kullanan girişler ortak bir eşzamanlı bağlantı sınırını paylaşır. Bu sınır dolduğunda mevcut müşteriler bağlı kalırken yeni bağlantılar bekleyebilir. TCP açıldıktan sonra TLS yanıtının gecikmesi başka nedenlerle de görülebilir.

## Kullanım

1. **Ayarlar → VPN bağlantı teşhisi** bölümünde ana sunucuyu veya ona bağlı bir otomatik tüneli seç. **Bağlantıyı test et** düğmesine bas.
2. Ana sunucu etkinse ve ortak sınır 16 ise 64 veya 100 seçebilirsin. Sınır 64 ise 100 seçeneği sunulur. Sunucunun CPU, bellek ve ağ kapasitesini dikkate al. Eşzamanlı oturum sayısı arttıkça kaynak kullanımı artabilir.
3. Ekrandaki eski ve yeni değerleri kontrol edip değişikliği onayla. İşlemden sonra ortak sınırı, bağlantı kuyruğunu ve her girişin TLS yanıtını yeniden kontrol et. Yeni bir istemciyle bağlantıyı da dene.

## Güvenli uygulama

- Panel güncellemesi sınırı otomatik olarak değiştirmez. İşlem için HTTPS üzerinden oturum açmış bir yönetici ve açık onay gerekir.
- Panel yalnızca tek bir genel `max-clients` satırını değiştirir. Beklenen eski değer değişmişse veya yapılandırma belirsizse işlem durur.
- Yeni yapılandırma önce `ocserv -t` ile denetlenir. Önceki dosya korumalı bir yedeğe yazılır ve içeriği doğrulanır. Panel, VPN servisine yeniden başlatma komutu vermeden ana sürece SIGHUP gönderir. Yeniden okuma komutu veya servis kontrolü başarısız olursa önceki yapılandırmayı geri yüklemeyi dener.
- Müşteri başına cihaz sınırları, tünel izinleri, kimlik bilgileri, WireGuard, DNS, MTU ve sertifika ayarları korunur. Bu işlem bant genişliğini artırmaz.
