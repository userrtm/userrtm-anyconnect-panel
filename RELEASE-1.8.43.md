# UserrTM AnyConnect Panel v1.8.43

## Müşteri trafik geçmişi

- Yönetilen bir VPN sunucusu kaldırıldığında, panel müşterilerin son bildirilen indirme ve yükleme miktarlarını toplamda tutar. Kişisel kurulum sayfası da aynı geçmişi kullanır.
- Geçici bağlantı kaybı veya eksik ölçüm, kayıtlı baytları azaltmaz. Yeniden eklenen sunucunun eski sayaçları ikinci kez eklenmez. Silinip aynı adla tekrar açılan müşteri hesabı sıfırdan başlar.
- Eski sürümde silinmiş sunucuların kayıp verileri veya sunucunun hiç göndermediği trafik geri getirilemez. Eksik ölçümde kişisel sayfadaki ≥ işareti kaydedilen en düşük miktarı gösterir.

## Telegram yedekleri

**Ayarlar → Telegram yedekleme ve geri yükleme → Yedekleme durumu** bölümünde son başarılı gönderimi, sıradaki otomatik yedeği ve son hatanın zamanını ve nedenini görebilirsiniz. Başarı ve hata ayrı tutulur. Saatler cihazınızın yerel saatidir.

Gösterilen zaman otomatik gönderimin başlayabileceği en erken zamandır. Sunucu saatte bir kontrol eder. Başarılı bir elle gönderim de 5, 10 veya 24 saatlik aralığı yeniden başlatır. Otomatik gönderim kapalıyken elle yedek alabilirsiniz.

## Kararlı güncellemeler

- **Ayarlar → Panel güncellemesi → Güncellemeyi yükle** yolunu kullanın. Mevcut müşteri bağlantıları ve DNS ayarları korunur.
- v1.8.43 kurulduktan sonra panel, yeni bir sürüm sunmadan önce GitHub yayınını, sürüm etiketini, aynı kod için tamamlanan ana dal testlerini ve paketin sürümünü doğrular. Kurulumda yeniden kontrol eder. Doğrulama yapılamazsa güncelleme sunulmaz. **Sürümü kontrol et** ile tekrar deneyebilirsiniz.
- Eski sürümlerin güncelleme denetimi ilk geçişte kendi kurallarını kullanır. Yönetilen VPN sunucularını kendi kartlarından güncellediğinizde aynı denetim o sunucularda da geçerli olur. Bu sürüm uzak sunuculara otomatik kurulmaz.
