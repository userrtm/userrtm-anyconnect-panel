# UserrTM AnyConnect Panel v1.8.46

## Daha hızlı müşteri listesi

- Panel, müşteri ayrıntılarını kart açıldığında hazırlar. Bağlantı ve trafik özetleri kapalı kartlarda da güncel kalır.
- Otomatik yenilemede değişmeyen satırların içeriği korunur. Başka bir sayfadayken müşteri tablosunun hazırlanması ertelenir. Geri alma kayıtları Ayarlar açıldığında yüklenir.
- Sunucu aynı istekte müşteri, tünel ve ağ ayarlarını tekrar okumaz. Servis ve günlük sorguları müşteri kilidi bırakıldıktan sonra paralel çalışır.

## Tünel girişinde TLS zaman aşımı

**VPN sunucuları** bölümünde hata veren yönetilen girişin kartından **Yeniden kontrol et** düğmesine basın. Aynı kontrol müşteri ekleme formunda da bulunur.

- Panel, aynı VPN servisine giden kontrolleri kısa aralıklarla başlatır. Bir TLS zaman aşımından sonra ikinci denemede küçük TCP parçaları kullanır ve TLS sırasında HTTP/1.1 desteğini bildirir. İkinci denemede TCP bağlantısı reddedilirse panel son hatayı gösterir.
- Genel giriş adresinin DNS sonucu, kayıtlı IPv4 adresi, alan adı ve sertifika zinciri doğrulanır. Tanılama ekranı da otomatik girişlerde aynı doğrulama yolunu kullanır.
- Önceden doğrulanmış bir girişte dış TLS zaman aşımı tekrarlanırsa panel ana sunucunun aynı alan adıyla sunduğu sertifikayı ayrıca sınar. Sonuç alınabilirse kartta iki kontrolü birlikte görürsünüz.
- **Ana sunucuda sertifika doğrulandı** mesajı gelirse dış giriş ile ana sunucu arasındaki yolu inceleyin. Yerel kontrol de başarısız olursa kartta belirtilen TCP, TLS veya sertifika sorununu ana sunucuda kontrol edin.

Mevcut oturumlar açık kalabilir. Dış TLS kontrolü başarılı olana kadar o girişe yeni müşteri atanamaz. Doğrulama başarılı olduğunda kısıtlama otomatik kalkar. Kontrol VPN servisini yeniden başlatmaz, sertifika denetimini gevşetmez ve müşteri ayarlarını değiştirmez.

## Güncelleme

Ana panelde **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Giriş VPS’lerini yeniden kurmaya veya müşterilere yeni profil göndermeye gerek yoktur. Paket DNS, MTU ve WireGuard ayarlarını korur. Gerekirse **Ayarlar → Panel sürümleri ve geri alma** bölümünden önceki sürüme dönün.
