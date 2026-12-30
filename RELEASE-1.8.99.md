# v1.8.99 · Sunucu boşken parolasız girişi etkinleştirme

Yönetici, ilk etkinleştirmeyi artık panelden planlayabilir. Güncelleme tek başına sunucuda sertifikayla girişi etkinleştirmez ve cihaz kaydına izin vermez. Mevcut parola girişi, müşteri atamaları, bağlantı sınırları ve ağ tercihleri korunur.

## Sunucuları hazırlama

1. Ana paneli ve etkinleştirilecek bağımsız Node ajanlarını v1.8.99 sürümüne yükseltin. VPN motoru değişikliği gerekmez. Panelin yönettiği standart `plain` doğrulaması ve bağlantı denetimi gereklidir. Özel doğrulama, farklı parola dosyaları ve PAM yapılandırmaları otomatik dönüştürülmez.
2. **Müşteriler → Diğer işlemler → Parolasız giriş** bölümünü açın. Hesabı, atanmış sunucuları ve her birinin durumunu kontrol edin. Ana VPN üzerinden geçen tüneller aynı VPN hizmetini kullanır ve listede **Ana VPN** olarak birlikte görünür.
3. **Boşken etkinleştir** seçeneğini onaylayın. Panel aynı anda bir plan tutar. Plan en çok 24 saat geçerlidir. Her sunucu kendi oturumlarının bitmesini bekler. Ana VPN periyodik bakımda, bağımsız Node kendi eşitlemesinde kontrol edilir. Sunucuların aynı anda boş olması gerekmez.
4. **Yenile** ile ilerlemeyi kontrol edin. İlk etkinleştirme sunucunun VPN hizmetini yeniden başlatır. Açık oturum görülürse işlem ertelenir. Geçiş sırasında yeni bağlantılar kısa süre bekleyebilir. Bir sunucuyu hazırlamak o hizmette sertifika desteğini açar. Başka müşteriler için cihaz kayıt izni oluşturmaz.

## Bir telefonu kaydetme

1. Gerekli sunucuların tamamı hazır olduğunda müşterinin kimliğini doğrulayın. Müşteri hazırken **10 dakikalık izin ver** seçeneğini kullanın. Bu izin tek kullanımlıktır. İzin verildikten sonra kişisel kurulum sayfası VPN parolasını tekrar göstermez.
2. Müşteri kişisel HTTPS kurulum sayfasında **Cisco** seçer, VPN kullanıcı adını ve parolasını doğrular. Şifreli `.p12` dosyasını ayrı dosya parolasıyla Cisco’ya aktarır ve kişisel profili içe alır. Dosya ve kod paylaşılmamalıdır. Aktarımdan sonra indirilen kopyayı ve panoyu temizleyin.
3. Kişisel profil, atanmış sunucularda otomatik sertifika seçimini ister. Yeni bir sunucu atandığında sunucu hazırlandıktan ve güncel hesap listesini onayladıktan sonra profil yenilenir. Geçerli sertifika yeniden kullanılabilir. Normal parola ile bağlantı kurmak telefonu kaydetmez.

## İptal ve geri dönüş

- **Başlamamış işlemleri durdur** ile sıradaki işlemleri iptal edin. Başlamış veya Node’a gönderilmiş işler tamamlanabilir. Hazır sunucular açık kalır. Hesap, parola, profil veya onaylanan sunucu kümesi değişirse bekleyen işler için güncel listeyle yeniden onay gerekir. Panel sunucusu yeniden başlatılırsa geçici plan kaybolabilir.
- Başarısız bir geçişte önceki yapılandırma geri yüklenmeye çalışılır. Aynı işlem sürekli yeniden başlatılmaz. Hata veya yarım kalmış bir geçişte servis durumunu, parola ile bağlantıyı ve Node eşitlemesini kontrol edin. Sorun giderildikten sonra bekleyen planı iptal edip yeniden onaylayın.
- **İzni kapat** ile henüz kullanılmamış kayıt iznini kapatın. Telefon kaybolursa **Sertifikayı iptal et** seçeneğini kullanın. İptal, bu sertifika ile yeni bağlantıları engeller. Açık oturumu sonlandırmaz. Dosya fiziksel telefona kilitli değildir.
- Yazılımı geri almadan önce bekleyen planı durdurun ve gönderilen işlemlerin tamamlanmasını bekleyin. Gerekirse [v1.8.98 geri dönüş adımlarını](RELEASE-1.8.98.md) izleyerek yalnız boş sunucularda sertifika girişini kapatın. Özellikle yarım kalmış bir etkinleştirmede dosyaları elle silmeden önce hizmeti ve günlükleri inceleyin.

## Doğrulama sınırı

Ayrı ortamda panel, ana VPN ve üç Node ile kayıt, yetki, hata ve geri dönüş senaryoları sınandı. Sistem hizmeti çağrılarında test karşılıkları kullanıldı. Gerçek telefonda Cisco’nun sertifikayı otomatik seçmesi ve ağ değişikliği sonrası yeniden bağlanması ayrıca doğrulanmalıdır. Elle eklenen profil, birden çok sertifika veya eski VPN motoru ek seçim gerektirebilir.
