# v1.8.98 · Telefonda sertifikayla giriş

Bu özellik isteğe bağlıdır. Standart parola girişi korunur. Panelde bir kullanıcıya ait Node, tünel, birincil ve yedek sunucu seçimleri değiştirilmez. Mevcut VPN motoru kendiliğinden güncellenmez.

## İlk kayıt

1. Yönetici, müşterinin kimliğini ve kişisel bağlantının gizli kaldığını doğrular. Bağlantının ve eski parolanın başkasına geçtiğinden şüpheleniyorsa izin vermeden önce bilgileri yeniler. Müşteri hazırken **Müşteriler → Parolasız giriş → 10 dakikalık izin ver** seçeneğini kullanır.
2. Müşteri HTTPS üzerinden kendi kurulum sayfasında **Cisco** seçer ve VPN kullanıcı adıyla parolasını bir kez doğrular. Bu izin bir kayıt içindir. İzin verildikten sonra kişisel sayfada VPN parolası yeniden gösterilmez. İznin süresinin dolması veya iptali bunu değiştirmez.
3. Müşteri şifreli `.p12` dosyasını indirip Cisco’ya aktarır. İçe aktarırken ekrandaki ayrı dosya parolasını girer. Sayfa, dosyayı ve açma parolasını beş dakika sonra temizler. İndirilen kopyalar ve pano ayrıca temizlenmelidir. Dosya ve kodu başkasına göndermeyin. Bu dosya fiziksel telefona kilitli değildir.
4. Sertifika kurulduktan sonra müşteri panelden kişisel Cisco profilini içe aktarır. Tüm yetkili sunucularda otomatik seçim istenir. Yeni bir sunucuya erişim verilirse, o sunucu hazır olduğunda aynı sertifikayla güncel kişisel profil kullanılabilir. Manuel eklenen bağlantılarda veya birden çok uygun kimlik olduğunda istemci ayrıca sertifika seçimi isteyebilir.

## Yönetim ve sınırlar

- Sertifika en çok 365 gün geçerlidir. Panel her yeni bağlantıda hesabın güncel durumunu, süresini ve sunucu yetkisini kontrol eder. Bir hesaptaki kayıt sayısı bağlantı sınırıyla ve en çok 10 cihazla sınırlıdır. Kurulum genelinde en fazla 640 süresi dolmamış kayıt tutulur.
- Telefon kaybolursa veya indirme yarıda kalırsa ilgili sertifikayı iptal edin. Yeni kayıt için yeniden izin verin. İptal, sertifikayla yeni girişleri engeller. Açık oturumu sonlandırmaz. Parola da sızdıysa parolayı değiştirin ve mevcut oturumları ayrıca inceleyin.
- Parola veya profil kimliği değişirse eski sertifika geçersiz olur. Yeni cihaz, sertifikanın silinmesi ve süresinin dolması yeni kayıt gerektirir. Sunucu erişimi tek başına değiştiğinde yeniden sertifika üretmek gerekmez.
- Sunucuda sertifikayı imzalayan özel anahtar ve müşterinin özel anahtarı saklanmaz. Cihaz kaydı, açık kayıt izni ve sunucunun cihaz güven listesi taşınabilir yedeğe alınmaz. Kayıt izni verilen kullanıcılar için yeni yedeklerde kurulum sayfasının çözülebilir parola kopyası da yer almaz. Parola doğrulama kaydı ve atamalar korunur. Eski yedeklerdeki kurulum bağlantılarını geri yükleme sonrasında ayrıca kontrol edin.

## Ayrı ortamda etkinleştirme ve geri dönüş

Önce ana panel, bağlantı denetimi ve ilgili Node ajanları güncel olmalıdır. Kurulum yalnız panelin yönettiği standart `plain` yapılandırmasında desteklenir. Özel doğrulama ve PAM yapılandırmalarının üzerine yazılmaz. Sadece atanmış sunucuların tümü hazırsa kayıt açılır. Ana panelden geçen bağlantılar için ana VPN sunucusu da hazır olmalıdır.

- İlk etkinleştirme ve devreden çıkarma, bağlantı denetimi ve servis yeniden başlatması gerektirir. Yalnız oturum sayısı sıfırken, önce ayrı bir deneme ortamında değerlendirin. Komutlar müşteri kaydı sırasında çalıştırılmaz.
- Ana VPN sunucusunda `/usr/local/sbin/ocserv-panel-helper --device-login enable`, ilgili bağımsız Node üzerinde `/usr/local/sbin/any-node device-login --enable` kullanılır. Node eşitlemesi sonrasında hazır durumunu kontrol edin.
- Yeni kayıt ve iptallerde güven listesi servis yeniden başlatılmadan yenilenir. Eşitleme tamamlanana kadar yeni kaydın kullanılabilirliği gecikebilir.
- Geri dönüşte boş Node’larda `/usr/local/sbin/any-node device-login --disable`, boş ana VPN sunucusunda `/usr/local/sbin/ocserv-panel-helper --device-login disable` kullanın. Eski yazılıma dönmeden önce tüm girişlerde sertifika doğrulamasının kapandığını ve parola girişinin çalıştığını doğrulayın.

## Doğrulama durumu

Bu adayın laboratuvar testleri, fiziksel telefon üzerinde Cisco ile uçtan uca VPN bağlantısı kurulduğunu göstermez. Özellikle eski VPN motorunda grup seçimi, yeni profil içe aktarma ve şebeke değişiminden sonra yeniden giriş davranışı doğrulanmalıdır. Bir sunucuda sertifika desteği kapalıysa olağan parola girişi gerekebilir.
