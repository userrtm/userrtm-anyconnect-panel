# v1.8.77 · Mobil video ve bağlantı koruması

## Mobil video

**VPN sunucuları → Node → Mobil videoyu iyileştir** düğmesi, ana sunucu ile aynı ocserv 1.6.1 mobile-recovery derlemesindeki uygun Ubuntu 22.04 ve 24.04 amd64 node’ları için sunulur. Önce paneli ve hedef node ajanını güncelleyin. Motor değişikliği ayrı ve isteğe bağlıdır. Ana VPN hizmeti yeniden başlatılmaz.

- Yeni **mobile-adaptive** derlemesi iOS oturumunda, küçük ve büyük DTLS yoklamalarını karşılaştırır. Yalnızca yanıt türünü döndüren istemcilerde küçük paketlerle kontrol turu ve ters sırayla karşılaştırma gerekir. Yanıt gelmemesi tek başına boyut sorunu sayılmaz.
- Ölçüm büyük paketlerin taşınamadığını gösterirse yalnızca sınırı aşan veri oturumun mevcut TLS bağlantısına aktarılır. Küçük paketler DTLS kullanmaya devam edebilir. İki başarılı ara boy ölçümü sınırı yükseltir. İki başarılı tam boy ölçümü normal davranışı geri getirir. Genel MTU, DNS ve kullanıcıların erişim hakları değişmez.
- Doğrulanan yeni UDP bağlantısında önceki yolun ölçümleri bırakılır. Bu işlem mevcut TLS oturumu sürdüğü sürece ağ geçişinde toparlanmaya yardımcı olur.
- Aktif bağlantı, oturum denetimi hatası veya devam eden giriş varsa kurulum durur. Meşgul sonucunda **Boşalınca eşitle** bir kez denemek için en fazla 24 saat bekler. Boş sunucuda yeni girişler kısa süre bekleyebilir. Hazırlanan paket ve yedek denetlenir. Sağlık denetimi başarısız olursa önceki hizmete dönüş denenir. **Önceki mobil sürüme dön** ancak önceki ve güncel dosya özetlerinin kayıtlı çiftle eşleşmesi halinde uygulanır.
- Daha önce hazırlanan eski bir adaptive dizini otomatik olarak değiştirilmez. Yeni worker işareti yoksa kurulum doğrulamayı geçmez.

### Olası akış duraklamaları

Aktif bir adaptive node’da **Durum ve araçlar** bölümünde en fazla son 60 saniyenin toplamı görünür. Yerel sayaçlar saniyede bir örneklenir. İki saniye boyunca saniyede en az 64 KiB indirme sonrası, karşı yönde veri gelirken indirme iki saniye boyunca 4 KiB/sn altına inerse bir belirti sayılır. Panel bu bilgiyi node’un olağan raporuyla alır. Yalnızca toplu sayılar iletilir. Paket içeriği, uygulama, izlenen video ve adres kaydedilmez. Normal tamponlama da belirti oluşturabilir. Bu ölçüm, videonun gerçekten durduğunu veya sorunun kaynağını kanıtlamaz.

## Kişisel profiller ve müşteri işlemleri

- İsteğe bağlı **Kişisel profillerde yük dağıtımı** varsayılan olarak kapalıdır. Kişisel profil yeniden alındığında, yetkili ve güncel ölçümü bulunan en az iki uygun giriş arasından daha az oturumlu olan öne çıkar. Elle seçim ve mevcut oturumlar korunur. Kurulu profillere arka planda değişiklik gönderilmez.
- Toplu müşteri seçimi arama ve filtreleri devralır. Seçimi genişletmek ayrı bir işlemdir. Tünel işlemlerinde 120 saniyelik önizleme etkilenen hesaplar ve oturumlarla karşılaştırılır. Etki değiştiğinde önizleme yenilenmelidir.
- Abonelik süresi başka sekmeden değiştirilmişse eski form ile üzerine yazılamaz. Değişmeyen satırlar, açık müşteri kartı, kesinti geçmişi ve kaydırma konumu korunur.

## Doğrulama

Yalıtılmış ağlarda iOS ve Android platformu bildiren Linux OpenConnect istemcileri, beş tünel, büyük UDP paketlerinin seçici kaybı, UDP port değişimi, uzun boşta kalma, ardışık video boyutlu veri aktarımı ve 100 eşzamanlı bağlantı sınanır. Bu testler gerçek telefonlardaki Cisco Secure Client veya TikTok oynatıcısını çalıştırmaz.

Gerçek cihazda aynı giriş ve aynı ağda kısa videoları arka arkaya oynatın. Wi-Fi ve hücresel ağı ayrı ayrı ölçün. Ardından ağ değiştirip oynatmanın ve oturumun devamını kontrol edin. Takılma saatini paneldeki son ölçümle karşılaştırın. Yalnız bir uygulamada görülen sorun, bu testlerle tek başına VPN’e bağlanamaz.
