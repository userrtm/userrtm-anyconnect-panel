# v1.8.84 · Mobil müşteri işlemleri ve tek onay

## Müşteri listesi

- Telefonda seçilen satır mor bir çizgiyle belirginleşir. Hemen altında **Link, QR, Cihaz, Süre ve Diğer** düğmeleri tek sırada görünür. Başka müşteriye dokunun, önceki satır kapanır.
- **Diğer → Müşteri ayrıntıları** altında yönetici notu, favori, oturum bilgileri ve bağlantı geçmişi yer alır. Masaüstünde ayrıntılar doğrudan satırda açılır.
- Tek müşterinin **Node erişimi** listesinden **Ana panel sunucusu** seçeneği kaldırıldı. Önceden verilmiş açık ana sunucu izni, başka bir node seçerken korunur. İzin özeti bu izni göstermeye devam eder. Toplu yönetim ve sunucu yönetimi yerinde kalır.
- Eski listede seçilen kullanıcı adı farklı bir hesaba verildiyse o satırdan node izni değiştirilemez. Müşteri listesini yenileyin.

## Panel ve onaylar

- Menüler, sayfalar ve müşteri satırları açılırken bekleten animasyonlar kaldırıldı. Kapalı raporların tabloları ihtiyaç anında hazırlanır. Genel bakışta özetler güncellenir.
- İşlem onay kutuları kaldırıldı. **Kaydet** ile açılan tek pencerede etkiyi inceleyin. **Vazgeç** formdaki seçimlerinizi korur. **Onaylıyorum** değişikliği uygular. Müşteri seçme, işlev açma ve parola doğrulama alanları korunur.
- Tünel ve node erişiminde sunucu, onaylanan değişikliğin hâlâ geçerli olduğunu denetler. Önizleme eskidiyse yeniden gözden geçirin.

## Kapsam

Bu sürümde taşıma işlemi hâlâ açık VPN oturumlarını etkileyebilir. Onay penceresindeki uyarıları kontrol edin. Müşteri VPN’i kapatana kadar taşımayı bekletme özelliği sonraki bir aşamaya ayrıldı. Panel güncellemesi tek başına müşteri izinlerini değiştirmez ve VPN motoru değişimi başlatmaz.
