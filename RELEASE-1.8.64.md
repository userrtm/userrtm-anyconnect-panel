# v1.8.64 · ocserv 1.6.1 uyumluluğu

## Panelde neler değişiyor?

- Panel, ocserv 1.3.0 için gereken giriş ayarlarını korur. 1.6.1 ile girişlerin ortak UDP portu yalnızca ana bölümde tanımlanır. Farklı veya belirsiz portlar otomatik olarak silinmez.
- Girişler yeniden oluşturulurken kimlik doğrulama, oturum kaydı, DNS ve rota listeleri birlikte ele alınır. Bir girişin özel ağ ayarı başka bir girişe taşınmaz.
- Panel, yeniden bağlanan cihazları izlerken oturumun başlangıcıyla son bağlantının zamanını ayırır. Belirsiz kimliklerde bağlantı kesme işlemini durdurur. Eksik trafik sayaçlarını ayrı değerlendirir.

## Geçiş kontrolü

Bu sürüm ocserv paketini yükseltmez. Mevcut v1.8.63 panelini güncellediğinizde çalışan VPN’in portu, WireGuard ayarları ve müşteri hesapları korunur. ocserv sürümünü değiştirmek ayrı bir bakım işlemidir.

Panel kurulduktan sonra güvenilir bir yerel ocserv çalıştırılabilir dosyasını `update_panel.py --check-ocserv /tam/yol/ocserv` ile denetleyebilirsiniz. Denetim geçici bir kopyayı sınar. Çalışan servisi durdurmaz ve yapılandırmayı değiştirmez. Çıktıda sürüm, sanal sunucu sayısı ve kopyadan çıkarılan UDP satırı sayısı bulunur. Bu kontrol hesapla giriş veya ağ erişimini sınamaz.

Geçişten önce eski ocserv paketini, servis dosyalarını, sertifikaları, müşteri verilerini ve ağ ayarlarını ayrıca yedekleyin. Panelin yazılım yedeği ocserv paketini geri getirmez. Yeni sürümle ilk normal başlatmada panelin başlangıç denetimi, eşleşen port tekrarlarını temizlemeden önce aday dosyayı doğrular ve eski dosyanın kopyasını saklar. Doğrulama başarısız olursa eski dosya korunur.

## Yayın testleri

- ocserv 1.3.0 ve 1.6.1 için birbirinden bağımsız Linux ortamlarında beş WireGuard girişi, beş ayrı sertifika, eşzamanlı bağlantılar, çift yönlü trafik, DTLS, zorunlu TCP ve yeniden bağlanma.
- Her sürümde ayrıca 100 eşzamanlı oturumla veri aktarımı, cihaz sınırı, panel güncellemesi, yedekleme ve geri dönüş.
- Linux OpenConnect ile iOS ve Android istemci tanımları kullanılır. Testler gerçek müşteri sunucularına bağlanmaz. Fiziksel telefonların uyku davranışı ve operatör hattındaki video performansı bu testlerle ölçülmez.
