# v1.8.89 · Aynı VPS’te tünel ve node dönüşümü

v1.8.88’deki ortak sunucu seçimi, tek kurulum düğmesi ve elle cihaz sınırı bu sürümde de yer alır. Paneli güncellemek hiçbir VPS’in rolünü kendiliğinden değiştirmez.

## Kullanım

1. Ana paneli yedekleyip v1.8.89’a güncelleyin. **VPN sunucuları** bölümünde değiştirmek istediğiniz sunucunun kartını açın.
2. **Node’a dönüştür** veya **Tünele dönüştür** düğmesini seçin. Alan adını kontrol edin ve dönüşüm kodunu oluşturun. Kod 30 dakika geçerlidir ve yalnızca bu sunucu, bu panel ve seçilen yön için kullanılabilir.
3. Panelin verdiği komutu **dönüştürülecek VPS’te** root olarak çalıştırın. Normal node veya tünel kurulum komutu eski rolü tanır. Tek kullanımlık kodu gizli giriş alanına yapıştırın. Kodu komuta eklemeyin. Tünelden node’a geçişte sertifika için e-posta istenebilir.
4. Başarı iletisini bekleyin. Müşteri hesapları, kişisel bağlantılar, kalan süreler, eşzamanlı cihaz sınırları ve diğer sunuculara özel izinler korunur. Panelde yeni sunucu kartını ve atamaları kontrol edin.

## Geçiş sırasında

- Açık bağlantılar zorla kapatılmaz. Betik oturumların bitmesini beş dakikaya kadar bekler. Durumu doğrulayamazsa veya sunucu hâlâ kullanılıyorsa geçişi durdurur. Boş sunucuda rol değiştirilirken o adrese **yeni bağlantılar geçici olarak kabul edilmez**.
- Betik VPS yapılandırmasını ve paneldeki atamaları yedekler. Yeni rolün ajanı, VPN, sertifika ve erişim kontrolleri tamamlanınca atamalar kaydedilir. Eski kayıt kaldırılır. Eski role özgü dosyalar VPS’te yalnızca root tarafından erişilebilen `/var/lib/userrtm-roles/` dizininde saklanır.
- Geçiş doğrulanamazsa eski rol geri yüklenir. SSH veya panel bağlantısı kesilirse sonucu tahmin etmeyin. Aynı kurulum komutunu aynı VPS’te yeniden çalıştırın. Betik kayıtlı işlem sonucunu panelden öğrenerek kurtarmayı tamamlar. Elle silme yapmayın.

## Uygun sunucular

Aynı alan adını ve tek genel IPv4 adresini kullanan otomatik WireGuard girişleri ile güncel, erişim denetimi etkin 443 portlu node’lar desteklenir. Ana panel, merkez sunucu, elle yapılandırılmış tünel çıkışı ve yönetilmeyen servisler kapsam dışıdır. Panelin tünel merkezi hazır olmalı, DNS aynı VPS’i göstermeli ve sertifika doğrulaması için TCP 80, VPN için TCP/UDP 443 erişilebilir olmalıdır.

Genel erişimi ve özel müşteri atamalarını aynı anda kullanan bir node’un dönüşümü genel müşterilerin erişimini kaldıracaksa işlem başlamaz. Bekleyen taşıma veya başka bir kurulumla çakışan işlemler ertelenir. Tüm tüneller veya tüm node’lar izninde kalan sunucular korunur, dönüştürülen sunucunun yeni rolüne de izin verilir. Son sunucu dönüştürülüyorsa izin genel erişime açılmaz.
