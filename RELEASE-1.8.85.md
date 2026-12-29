# v1.8.85 · Saatlik test anahtarları ve süresi dolan profiller

## Test hesabı açma

1. **Müşteriler → Müşteri ekle** menüsünde kullanıcı adını ve parolayı yazın veya **↻ Ad ve şifre üret** düğmesine dokunun. Tekrar dokunursanız ikisi de yenilenir. **Güvenli şifre üret** yalnızca parolayı değiştirir.
2. **Abonelik süresi** alanında **Test · 1 saat** veya **Test · 2 saat** seçin. Normal hesaplarda gün, tarih ve sınırsız süre seçenekleri korunur.
3. **Müşteri oluştur** ile kaydedin. Süreyi sunucu, oluşturma isteği sırasında hesaplar. Geri sayım ilk bağlantıyı beklemez. Süre dolduğunda yeni bağlantıya izin verilmez. Açık oturum ilk otomatik süre kontrolünde kapatılır.

Otomatik oluşturulan ad ve parola birbirinden bağımsızdır. Küçük harfler ile 2–9 arasındaki rakamlar kullanılır. Panel mevcut listedeki adları atlar. Aynı adı başka bir yönetici önce kaydederse sunucu mevcut hesabın üzerine yazmayı reddeder. Tekrar üretip kaydedebilirsiniz.

## Süresi dolan hesapları temizleme

**Ayarlar → Süresi dolan profiller** bölümünde seçeneklerden birini belirleyip **Kaydet** düğmesine dokunun. Etkilenecek profil sayısını inceleyip **Onaylıyorum** ile ayarı kaydedin.

| Seçenek | Sonuç |
|---|---|
| Manuel | İlk kurulumda ve daha önce tercih yapılmamış güncellemelerde geçerlidir. Hesaplar siz silene kadar listede kalır. |
| 3 gün sonra | Aboneliğin bittiği andan itibaren 72 saat geçen uygun profiller çöp kutusuna taşınır. |
| 7 gün sonra | Aynı işlem 168 saat sonra yapılır. |

Bu ayar normal ve test hesaplarının ikisini de kapsar. **Önceden süresi dolmuş hesaplar da kapsama girer.** Bekleme süresi VPN kullanım hakkını uzatmaz. Onay ekranındaki sayı, seçilen süreyi o anda doldurmuş profil sayısıdır. Liste veya ayar değişirse panel yeni bilgileri incelemenizi isteyebilir.

- Otomatik temizlik, mevcut beş dakikalık süre kontrolünde çalışır. Ayar kaydedildiği anda hesap silinmez. Her turda en fazla 10 hesap işlenir. Yoğunlukta kalan hesaplar sonraki turlara bırakılır.
- Önce güncel ayar, hesap kimliği, bitiş tarihi, parola kilidi ve açık oturumlar kontrol edilir. Süresi uzatılan ve elle durdurulan hesaplar korunur. Oturum veya node durumu doğrulanamayan hesaplar bekletilir.
- **Manuel** seçeneğine geri dönmek henüz işlem görmemiş hesapları korur. Daha önce silinenler otomatik olarak geri gelmez.
- Mevcut çöp kutusu en son 100 kaydın ayarlarını tutar. Eski parola ve bağlantı anahtarları geri getirilmez. Geri yüklenen bir hesap yeni bir parolayla kapalı olarak oluşturulur. Erişimi açmadan önce süreyi kontrol edin.

Bu aşama müşterinin kullandığı tüneli veya node’u değiştirmez. Müşteri VPN’i kapatana kadar taşımayı bekletme özelliği sonraki bir aşamadadır.
