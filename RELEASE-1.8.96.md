# UserrTM AnyConnect Panel v1.8.96

## Yeni VPS’e geçiş

- Müşterilerin bağlı olduğu Node kaydından **Yeni VPS’e geç** seçeneğini açın. Aynı sunucuda yalnız IP değişikliği için ayrı yolu kullanın. Yanlışlıkla IP değişikliği başlattıysanız aynı alan adı ve hedef IP ile yeni VPS kaydına geçebilirsiniz.
- Kaybolan veya süresi biten tek kullanımlık kodu aynı işlemden yenileyin. Yenileme önceki kodu geçersiz kılar. Geçerli bir kayıt yapıldıysa tekrar kayıt yerine eşitlemeyi ve sertifika durumunu izleyin. Panel eşitleme sırasında kullanılan kodun yanlışlıkla yenilenmesini engeller.
- Kurulumun ve kayıt tekrarının komutları ayrıdır. Kod gizli isteme girilir. Yeni ajan kayıt ile eşitlemeyi sıraya alır. İlk raporda bazı geçici ağ hatalarını bir kez daha dener. Kayıt kodu ve yetki reddi otomatik tekrarlanmaz.
- Yeni VPS hazırsa ve eski oturum kayıtları geçişi engelliyorsa, eski sunucudan 65 saniyeden uzun süre haber alınmadığında **Şimdi geçir** seçeneği sunulabilir. Önce eski VPS’in kapandığını doğrulayın. Panel DNS, TLS ve VPN denetimlerini yapar. Hedef değişirse veya eski sunucu yeniden rapor verirse onayı geçersiz kılar.
- Node kimliği, mevcut müşteri atamaları, aktif ve yedek seçimleri ile kayıtlı trafik geçmişi korunur. Eski ajanın erişimi sona erer. Açık oturumlar aktarılmaz. Son rapordan sonraki kullanım eksik kalabilir. Geçişten sonra eşitlemeyi, bekleyen müşteri taşıma işlemlerini ve otomatik yedeğe geçiş ayarını kontrol edin.

## Diğer değişiklikler

- Büyük müşteri listelerinde, sunucu seçiminde ve kişisel abonelik ekranında tekrarlı okumalar azaltıldı. Yönetici girişi, parola kuralları, süre sonu işlemleri ve müşteri kimliği kontrolleri güncellendi.
- Kısa ağ kesintilerinde yeniden bağlantı, oturum sınırları, çevrimdışı taşıma ve geciken trafik kayıtları iyileştirildi. Telefon araması sırasında bağlantının sürmesi cihaz, istemci ve operatöre de bağlıdır.
- Yeni Node ajanı IP havuzunu ve VPN işleminin TCP/UDP dinleyicilerini denetler. Eski ajanlarda doğrulanamayan kapasite tahmin edilmez. Sertifika işlemi başarısız olursa önceki hizmet durumu korunur.
- DNS yanıtları ve zaman aşımları, WireGuard ayarlarının eşitlenmesi ve başarısız işlemden geri dönme düzeltildi. Kurucu, indirilen kaynağı ve servis durumunu denetler.
- Yerel yedeklerin dosya izinleri, saklama ve kapasite uyarıları güncellendi. Eski güncelleyicilerle ilk geçişte müşteri kilidi yedeğin sıkıştırılması boyunca tutulmaz. Yarım kalan geçişin tespiti ve yazılım geri yükleme akışı iyileştirildi.

## Yükseltmeden önce

- Bayi API’sinde müşteri silme isteği, hesap oluşturulduğunda verilen `profile_token` değerini `expected_profile` olarak göndermelidir. Eski bir işi aynı adla açılan yeni hesaba uygulamayın. Ortak anahtar ağ ayarlarını okuyabilir. Ağ ayarlarını değiştirmek için ayrı bir `network.write` izni gerekir. [Entegrasyon ayrıntıları](https://github.com/userrtm/userrtm-anyconnect-panel/blob/v1.8.96/README.md).
- Doğrulanmış güncel bir yedek alın. Çok eski kurulumlarda ilk geçiş için bu sürümün doğrulanmış kurucusunu `--panel` ile kullanın. Yeni kurulumlarda yönetici parolası en az 15 karakter olmalıdır.
- Panel, Node ve tünel ajanları ayrı güncellenir. Ajan düzeltmeleri ilgili VPS güncellendiğinde devreye girer. VPN motoru değişimi ayrı bir işlemdir.
