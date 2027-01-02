# v1.8.106 · Ana VPN’de sertifikalı giriş

- Ana VPN ve yönetilen tünellerde yalnızca panelin parola doğrulaması ile birlikte kalan, tüm bölümlerde aynı olan Ubuntu varsayılan CA ve kullanıcı kimliği ayarları tanınır. Eski CA, telefon sertifikaları için güven listesine eklenmez. Özel veya kısmi sertifika ayarlarında işlem durur.
- Ana VPN’de **Şimdi etkinleştir** seçildiğinde giriş aşamasındaki bağlantılar da toplam sayıya dahildir. Her biri aynı çalışan işlem ve durumla yeniden doğrulanır. Bağlantı değişirse eski onay geçersiz olur. Boşta etkinleştirme için hâlâ hiçbir bağlantı bulunmaması gerekir.
- Panel, uyumsuz ayarları, bakım işlemini ve doğrulanamayan oturumları ayrı uyarılarla açıklar. Müşteri adı, oturum ayrıntıları ve dosya yolları bu uyarılara yazılmaz.

Ana panelin güncellenmesi sertifikalı girişi kendiliğinden açmaz. İlk etkinleştirme için seçilen hizmet yeniden başlatılır. O anda bağlı müşterilerin yeniden bağlanması gerekebilir. Mevcut sunucu atamaları, parola ile giriş ve telefon kayıtları korunur. Bu düzeltme için çalışan Node ajanlarının yeniden kurulması gerekmez.
