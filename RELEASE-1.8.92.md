# v1.8.92 · Çevrimdışı müşteri taşıma

## Bekleyen işlemler

**VPN kapanınca taşı** seçildiğinde panel, çıkış nedenini günlükte bulamadığı için çevrimdışı müşteriyi süresiz bekletebiliyordu. Bu sürüm, daha önce onaylanıp beklemeye alınmış istekleri de yeniden denetler. Geçerli istekleri iptal edip yeniden oluşturmanız gerekmez.

- Müşterinin çıkış kaydı doğrulanabiliyorsa mevcut hızlı kontrol sürer. Panel son çıkıştan sonra en az sekiz saniye bekler ve açık oturum kalmadığını tekrar kontrol eder.
- Çıkış nedeni doğrulanamıyorsa panel en az 60 saniyeye yayılan en az üç ayrı, güncel ve tam oturum kontrolü ister. Eski raporu tekrar okumak yeterli olmaz. Müşteri yeniden bağlanırsa kontrol baştan başlar.
- Bir sunucu rapor vermiyorsa, yeni bağlantı henüz doğrulanmamışsa veya hedef hazır değilse panel bekler. Önceden açılmış yerel bir oturumdan kalan bağlantı kaydı, güncel oturum listesi ve mevcut koruma süresi dikkate alınarak temizlenir.
- Panel, bekleyen taşımayı tamamlamak için çalışan VPN oturumlarını sonlandırmaz. **Hemen taşı** ayrı bir seçimdir ve yeni izinlerin dışında kalan bağlantıları kapatabilir.

## Panel ve müşteri bağlantısı

**Node erişimi** bölümündeki atanan ve çevrimiçi müşteri listeleri açıkken 15 saniyede bir yenilenir. Bekleme nedeni hedefin yanında görünür. Bir node üzerinde oturum görünmemesi, müşterinin diğer sunuculardan da çıktığını göstermez.

Taşıma tamamlanınca açık kişisel Cisco ve OpenConnect kurulum sayfaları, görünür durumdayken sonraki 30 saniyelik kontrolde yeni erişim bilgilerini alır. Uygulama kendiliğinden açılmaz. Telefona önceden kaydedilmiş profili yenilemek gerekebilir. Uzak node izinleri eşitleme sırasında alır.

Ana panel güncellemesi bekleyen istekleri korur. Daha önce onayladığınız taşımalardan artık istemediklerinizi **Taşıma bekleyenler** filtresinden kontrol edebilirsiniz.
