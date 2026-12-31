# v1.8.100 · Sunucu bazında parolasız giriş

**Müşteriler → müşteri kartı → Diğer işlemler → Parolasız giriş** ekranında uygun her sunucunun yanında **Şimdi etkinleştir** düğmesi bulunur. Ana panel ve ilgili Node ajanı v1.8.100 olmalıdır. Kurulum kendi başına etkinleştirme başlatmaz. Daha önce onaylanmış otomatik plan kendi süresi içinde çalışmaya devam eder.

## Oturumları koruyarak açma

**Boşken etkinleştir** seçildiğinde her sunucu kendi oturumlarının bitmesini bekler. Ana VPN için geçici izleyici yaklaşık 10 saniyede bir kontrol eder. Periyodik bakım da yedek olarak devam eder. Node’lar kendi eşitlemelerinde kontrol eder. Bir Node’un ya da tünelin dolu olması diğer sunucuların hazırlanmasını engellemez. Ana VPN’den geçen tüneller aynı VPN hizmetini paylaşır.

## Tek sunucuyu elle hazırlama

1. **Şimdi etkinleştir** ile sunucu adını ve açık oturum sayısını inceleyin. Önizleme sunucuyu yeniden başlatmaz.
2. Sunucu boşsa normal onay yeterlidir. Yeni bağlantılar kısa süre bekleyebilir. **Sunucu doluysa son onay o sunucudaki açık VPN bağlantılarını keser.** Buna diğer müşterilerin oturumları da dahildir. Bağlantıları korumak için vazgeçip otomatik planı kullanın.
3. Dolu sunucuda önce **Kesintiyi incele**, ardından yalnız kesintiyi kabul ediyorsanız **… oturumu kes ve etkinleştir** seçin. Onay 60 saniye geçerlidir ve gösterilen oturumlara bağlıdır. Oturumlar değiştirilirse aynı sayıda oturum olsa bile eski kesinti onayı geçmez. Güncel durumu yeniden inceleyin.
4. Ana VPN işi doğrudan başlatır. Node, isteği ilk uygun eşitlemede alır. Ajan normalde önceki eşitlemeden yaklaşık 15 saniye sonra yeniden çalışır. İsteğin alındığına ilişkin bildirimden sonra **Hazır** durumunu kontrol edin. Manuel isteğin süresi en çok 90 saniyedir. **Başlamamış işlemleri durdur** mevcut planın bekleyen adımlarını iptal eder. Daha önce gönderilen işler tamamlanabilir.

Tek sunucu seçimi diğer sunucular için yeni istek oluşturmaz. Önceden onaylanmış otomatik planın kalan hedefleri ve son tarihi korunur. Oturum bilgisi okunamazsa veya ajan güncel değilse canlı oturumları keserek etkinleştirme yapılmaz.

## Telefon kaydı

Sunucu desteği cihaz kaydından ayrıdır. Hesabın tüm gerekli sunucuları hazır olunca **10 dakikalık izin ver** seçeneği görünür. İlk kayıt ve Cisco’ya aktarma için [cihaz kurulum adımlarını](RELEASE-1.8.99.md) izleyin. Kullanıcı adıyla parola girişi, müşteri atamaları ve VPN motoru korunur.
