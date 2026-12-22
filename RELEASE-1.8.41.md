# UserrTM AnyConnect Panel v1.8.41

## Değişiklikler

- YouTube menüsü ve özel video çıkışı kaldırıldı. Eski ajanlara kapatma talimatı gönderilir. Özel DNS başlangıçta kapalıdır. Mevcut VPN çıkışı, DNS listesi, X-UI, MTU, TLS ve müşteri bağlantıları korunur.
- **Ayarlar → AdGuard Home · Özel DNS** üzerinden kendi filtreleriniz için bir VPN sunucusu ve hesap seçin. WireGuard üzerinden özel DNS ve bağlantı kontrolü geçer. Video ve diğer internet bağlantıları mevcut VPN çıkışını kullanır.
- **Ayarlar → DNS sunucuları → AdGuard DNS adreslerini doldur** düğmesi herkese açık AdGuard adreslerini girer. Kaydetmeden önce test edebilirsiniz. Kaydetmek genel VPN DNS ayarını değiştirir. Bu seçenekte AdGuard'ın genel filtreleri geçerlidir.
- Kişisel kurulum bağlantısı kalan süreyi ve toplam kullanılan trafiği gösterir. Sayfa yenilendiğinde değerler tekrar okunur. Eksik ölçümde ≥ işareti en az bu kadar trafik kaydedildiğini, — işareti ölçümün bulunmadığını gösterir. Ortak bağlantıda kişisel sayaçlar gösterilmez.
- Android OpenConnect sayfasında yeni profilin adresi düğmenin üstünde görünür. Bağlantı yalnız güncel sunucu adresini uygulamaya iletir. Uygulama eski profili seçili tutarsa **Connect → Selected server** bölümünde gösterilen adresi seçip güç düğmesine basın. Uygulamanın belgelenmiş bağlantı biçimi otomatik seçimi desteklediğini belirtmiyor.

## Mevcut Tiran filtresiyle geçiş

1. **Ayarlar → Panel güncellemesi → Güncellemeyi yükle** ile paneli güncelleyin. Eski video yönlendirmesi ilk başarılı eşitlemede kapanır. Ajanlar ayrıca güncellenir.
2. **Ayarlar → AdGuard Home · Özel DNS** bölümünü açın. Mevcut Tiran kaydını, VPN sunucusunu ve tek deneme hesabını kontrol edin. Eşleşmeyi silmeyin.
3. Tiran kartındaki **Güncelleme komutunu kopyala** ile aldığınız komutu Tiran'da çalıştırın. Ana sunucu kartındaki kendi komutunu AnyConnect oturumlarını yöneten VPS'te çalıştırın. Mevcut kurulumda yeni kod gerekmez. Her iki tarafta da ajan sürümü v1.8.41 olana kadar bekleyin.
4. **Özel DNS’i aç** ile seçimi onaylayın. Önceden kurulu filtrede ilk kurulum adımını atlayın. Genel DNS adreslerini değiştirmeniz gerekmez. Filtrelerinizi mevcut SSH bağlantısı üzerinden AdGuard Home'da yönetin. Yönetim arayüzü yalnız 127.0.0.1:37777 üzerinde dinler. Özel DNS hedefi tünel içindeki 10.244.231.1:30553'tür. Bu adresleri genel DNS kutusuna girmeyin ve internete açmayın.
5. Gerçek cihazda tek hesapla deneyin. AnyConnect VPS'inde `sudo /usr/bin/python3 -I /usr/local/lib/userrtm-youtube/tiran-dns.py status` çıktısından istemci DNS paketi sayısını kontrol edin. Aynı cihazda yeni siteler açtıktan sonra tekrar bakın. Test alan adları için `check.tiran.test` yanıtı 192.0.2.89, `ads.tiran.test` yanıtı 0.0.0.0 olmalıdır. Bu iki kuralı AdGuard Home'da koruyun. Erişim kesildiğinde normal DNS'e dönüşü ve diğer hesapların etkilenmediğini doğrulayın.

## İlk kez özel DNS kuracaklar

- DNS sunucusunu ekleyin, bir VPN sunucusunu ve bir hesabı kaydedin. Her makinede kendi kurulum komutunu çalıştırıp istendiğinde tek kullanımlık kodunu girin. WireGuard UDP portuna yalnız seçilen VPN sunucusundan izin verin.
- Eşleşmeden sonra özel DNS'i açın. İlk kurulum altında gösterilen komutları önce DNS sunucusunda, ardından VPN sunucusunda çalıştırın. Filtre hazır olana kadar normal DNS kullanılır.
- Yönetim için DNS sunucusunda `sudo /usr/bin/python3 -I /usr/local/lib/userrtm-youtube/tiran-dns.py panel` komutuyla parolayı yerelde oluşturun. SSH ile 127.0.0.1:37777 adresine yerel port yönlendirmesi yapın. Kullanıcı adı `local`. Mevcut giriş bilgileri ve özel kurallar güncellemede korunur.
- Her AdGuard Home kurulumu tek VPN sunucusunun WireGuard anahtarına ve tünel IP adresine bağlıdır. Başka sunucuya geçiş yeni bir güvenilir eşleştirme ve filtre bağı gerektirir. İlk denemeden sonra en çok 32 hesap seçilebilir.

## Sınırlar ve geri dönüş

- Yalnız VPN'in yapılandırdığı IPv4 DNS adreslerine giden standart TCP ve UDP 53 sorguları filtrelenir. IPv6 ve uygulama içi şifreli DNS bu kapsamın dışında kalabilir. Akıllı DNS etkinse kendi kuralları korunur. DNS filtresi aynı alan adından gelen reklam ve içeriği ayıramaz.
- **Özel DNS’i kapat** ile normal DNS'e dönebilirsiniz. Filtre dosyalarını korumak için kaldırma işlemi yapmayın. Yedek geri yüklenince özel DNS bağlantıları kapalı gelir ve yeniden eşleştirme gerekir. AdGuard Home'un yerel kurallarını ayrıca yedekleyin.
- Eski dosya ve hizmet adları, anahtarlar ve eşleşmeler korunsun diye yerinde bırakıldı. Önceki sürüme dönmeden önce özel DNS'i kapatın. Eski panel yeni DNS ayarlarını yönetemez. Eski sürüm yedeğinde etkin video yönlendirmesi ve eski ajanlar varsa yeniden etkinleşebilir.
