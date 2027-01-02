# v1.8.105 · Sertifikalı giriş ve güncel sunucu seçimi

## VPS geçişi ve Node yönetimi

- Daha önce sertifikayla girişe açık bir Node taşındığında hazırlık isteği korunur. Yeni VPS’ye güvenmeden önce güncel atamalar, sunucu kimliği, sertifika listesi ve ajan yanıtı doğrulanır.
- Daha önce taşınmış bir Node için yönetici, kişisel denemedeki Sertifikalar ekranından yalnız o satırda **Boşken hazırla** seçeneğini kullanabilir. İstek 24 saat geçerlidir ve iptal edilebilir. İlk etkinleştirme ilgili VPN hizmetini yeniden başlatır. Oturumlar sürüyorsa ya da boşluk doğrulanamıyorsa işlem bekler.
- Uygun mevcut ve gelecek Node’ları otomatik hazırlama ayrı bir tercihtir. Varsayılan olarak kapalıdır. Ana VPN ve tünellerin ilk etkinleştirilmesi ayrıca yönetilir.

## Kişisel Cisco kurulumu

- Tek sunucu ve çoklu tünel sayfasında yalnızca hesaba atanmış ve hazır adresler görünür. Sunucu adı ile alan adı birlikte gösterilir. Her satır yalnız kendi adresini Cisco’ya ekler.
- Güncel adres, port ve sunucu kimliği işlem öncesinde tekrar kontrol edilir. Eski bir bağlantı başka bir sunucuya kendiliğinden yönlendirilmez.
- Kurulum parolası yalnız sertifika aktarımında görünür. Otomatik kopyalama ve elle kopyalama desteklenir. Bu parola VPN giriş parolasından ayrıdır.
- Yöneticiye özel kart adı gizli kalır. İsteğe bağlı müşteri adı eski tünel kayıtlarının biçimini korur.

## Güncelleme sırası

Güncel yedeği doğrulayın. Önce ana paneli, ardından Node yönetim ajanlarını tek tek güncelleyin. Her ajan için hazır durumunu, müşteri atamalarını ve oturumları kontrol edin. Bu güncelleme VPN motoru değişimi gerektirmez.

Kişisel bağlantıyla yeni telefon kaydı yalnız deneme hesabında ayrı yönetici onayı gerektirir. Eski bir kayıt penceresi bu izni kendiliğinden açmaz. Bu izin açıkken özel abonelik bağlantısına sahip kişiler hesaba yeni telefon sertifikası ekleyebilir. Bağlantıyı gizli tutun. Mevcut telefon kayıtları ve eşzamanlı oturum sınırları korunur.
