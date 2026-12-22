# UserrTM AnyConnect Panel v1.8.44

## Kalan süreye gün ekleme

**Müşteriler → müşteri adı → Süre → Gün ekle** yolunu açın. Örneğin 12 günü kalan hesaba 7 gün eklediğinizde 19 gün kalır. Kaydetmeden önce mevcut ve yeni bitiş tarihlerini görebilirsiniz.

- Süre dolmuşsa eklenen günler işlem anından başlar. Durdurulmuş hesaplar durdurulmuş kalır.
- Süresiz hesaplarda önce bir bitiş tarihi belirleyin. Yeni bitiş tarihi bugünden en fazla 3650 gün ileride olabilir.
- Bu sırada başka bir yönetici süreyi değiştirdiyse listeyi yenileyin. Aynı uzatma isteği iki kez uygulanmaz.

## Her cihazın bağlı olduğu sunucu

**Cihaz geçmişi (Clients) → Açık oturumlar** altında her bağlantı için ana sunucuyu, yönetilen VPN sunucusunu veya doğrulanmış giriş tünelini görebilirsiniz. Sunucu bildirdiğinde bağlantı zamanı ve TLS ya da DTLS bilgisi de görünür. Giriş doğrulanamıyorsa panel tahmin yürütmez. Eski cihaz kayıtlarına bugünkü sunucu bilgisi eklenmez.

## Cihaz sınırını düşürme

**Müşteriler → müşteri adı → ⋯ → Cihaz sınırı** bölümünde 1 ile 10 arasında yeni bir sınır seçin. **Oturumları incele** adımında yalnızca fazlalık kadar bağlantıyı işaretleyin. Örneğin üç açık oturumu ikiye düşürürken birini seçin. Açık oturum sayısı yeni sınırı aşmıyorsa seçim gerekmez.

- Önizleme 90 saniye geçerlidir. Oturumlar değiştiğinde veya güncel sunucu verisi bulunmadığında listeyi yenileyip tekrar deneyin. Başlangıç saati dakika hassasiyetindeyse yeni bir oturum için bir dakika beklemek gerekebilir.
- Uzak sunuculardaki kapatma istekleri sıraya alınır. Sunucu yalnızca eşleşen oturumu kapatır. İşlemden sonra açık oturumları tekrar kontrol edin.
- Oturum seçimi paneldeki yönetici işlemleri içindir. Bayi API’sinin mevcut sözleşmesi korunur.

## OpenConnect ve güncelleme

- Kurulum sayfası dört dilde, eski profil seçili kaldığında izlenecek adımı gösterir. Profili ekledikten sonra OpenConnect’te **Connect → Selected server** bölümünden güncel adresi seçin. Panel uygulamanın seçili profilini otomatik değiştirmez.
- **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu kullanın. Müşteri bağlantıları ve DNS ayarları korunur. Yeniden abonelik yüklemek gerekmez.
- Uzak sunucular otomatik güncellenmez. Ayrıntılı oturum bilgileri için **VPN sunucuları** bölümünde ilgili karttan **Node’u güncelle** seçeneğini kullanın.
