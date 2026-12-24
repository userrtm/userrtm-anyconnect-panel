# UserrTM AnyConnect Panel v1.8.60

## Clavister OneConnect

Mevcut kişisel ve ortak abonelik bağlantılarında artık Cisco Secure Client, OpenConnect ve Clavister OneConnect seçenekleri var. Yeni anahtar oluşturman gerekmez.

### iPhone’da ilk kurulum

1. Kişisel abonelik bağlantını Safari’de aç. **Clavister OneConnect** seçeneğine dokun. Uygulama yüklü değilse üstteki App Store düğmesini kullan.
2. **Kullanıcı adını kopyala ve profil ekle** düğmesine dokun. OneConnect açıldığında profil adını, sunucuyu ve portu kontrol et. Tarayıcı kopyalamaya izin veriyorsa kullanıcı adını doğrudan yapıştırabilirsin.
3. Parolayı almak için abonelik sayfasına dön ve **VPN parolası** yanındaki **Kopyala** düğmesini kullan. Kullanıcı adı kopyalanmadıysa onun da ayrı düğmesi var. Panelde parolan kayıtlı değilse mevcut VPN parolanı gir.
4. OneConnect’te bilgilerini girip profili kaydet. iOS’un VPN iznini onayla ve **Connect** düğmesine dokun. Kendi iPhone’unda parolanı hatırlatmak istiyorsan **Don’t save passwords in Keychain** kapalı kalsın. Saklama işlemini OneConnect ve iOS yönetir.

Ortak bağlantıda kullanıcı adı ve parola gösterilmez. Aboneliğin birden çok girişe izin veriyorsa yedek profilleri de aynı ekrandan ekleyebilirsin. Bu profiller arasında seçimi uygulamadan yaparsın.

### Diğer kurulum seçenekleri

- Bağlantı uygulamayı açmazsa **Uygulama açılmadı mı?** bölümündeki adresi kopyala. OneConnect’te **Add Configuration** ile profil oluştur ve belirtilen portu kullan.
- Başka bir ekrandan kuruyorsan profil QR kodunu OneConnect’te **Scan QR Code** ile deneyebilirsin. Tarayıcı kodu tanımazsa profil düğmesini veya elle eklemeyi kullan.
- Kurulum Türkçe, Türkmence, Rusça ve İngilizce sunulur. Android’de Google Play bağlantısı gösterilir.

### Gizlilik ve uyumluluk

OneConnect profil bağlantısında ve bu ekrandaki QR kodunda yalnızca profil adı, sunucu ve port bulunur. Kod tarayıcıda üretilir. Parola, kullanıcı adı, abonelik anahtarı ve tek kullanımlık Cisco kodu bu profile eklenmez. Kişisel abonelik bağlantısı hesap bilgilerine erişim sağladığı için gizli tutulmalıdır.

[Clavister’ın profil bağlantısı kılavuzu](https://kb.clavister.com/336146413/configure-clavister-oneconnect-using-deep-links) ve [iPhone kurulum adımları](https://kb.clavister.com/336136145/configure-clavister-oneconnect-for-macos-ios-and-ipados-towards-netwall) temel alındı. Clavister, ocserv için resmî destek sunmuyor. Uygulama sürümüne göre davranış değişebilir. Cisco Secure Client ve OpenConnect seçenekleri korunuyor.

Panelin mevcut tünel izinleri, cihaz sınırları, gözlem süresi ve kurtarma tercihleri korunur.
