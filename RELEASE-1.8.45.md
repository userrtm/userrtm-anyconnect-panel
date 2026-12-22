# UserrTM AnyConnect Panel v1.8.45

## Tünel girişlerinde TLS kontrolü

WireGuard bağlıyken ve müşteriler çevrimiçiyken yeni bir bağlantının TLS doğrulaması gecikebilir. Panel, VPN sunucusu kartında ve müşteri ekleme formunda bu iki durumu ayrı gösterir.

- TCP bağlantısı kurulduktan sonra TLS yanıtı zaman aşımına uğrarsa panel aynı kayıtlı IPv4 adresine daha küçük TCP parçalarıyla yeniden bağlanır. İki deneme için toplam bağlantı süresi en fazla 12 saniyedir.
- Alan adı ve sertifika zinciri her iki bağlantıda da doğrulanır. Geçersiz sertifika kabul edilmez. Müşteri bağlantılarının MTU değeri, DNS ayarları ve WireGuard yapılandırması değişmez.
- Daha önce doğrulanmış bir girişte ilk geçici zaman aşımı sarı uyarı olarak görünür. Zaman aşımı tekrarlanırsa hata açıkça gösterilir. TLS doğrulaması tamamlanana kadar bu girişe yeni müşteri atanamaz.
- Doğrulaması başarılı olan giriş, diğer yavaş girişlerin sonuçlarını beklemeden tekrar kullanılabilir. Geç kalan eski bir yanıt, elle yapılan başarılı kontrolün üzerine yazılmaz.

## Müşteri eklerken

**Müşteriler → Müşteri ekle → Müşteri tüneli** bölümündeki **Yeniden kontrol et** düğmesini kullanabilirsiniz. Başka bir kontrol sürüyorsa veya son elle kontrolün üzerinden beş saniye geçmediyse panel bunu bildirir. Formdaki bilgiler korunur. Başarılı kontrolden sonra kaydı kendiniz onaylayın.

Hata devam ederse **VPN sunucuları** bölümünde ilgili girişin durumunu kontrol edin. Açık oturumların sürmesi, dışarıdan yeni bir TLS bağlantısı kurulabildiğini tek başına göstermez.

## Kurulum

Ana panelde **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu kullanın. Bu düzeltme için giriş VPS’lerini yeniden kurmanız veya müşterilere yeni abonelik bağlantısı göndermeniz gerekmez.
