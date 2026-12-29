# v1.8.90 · Sunucu listesi, müşteri erişimi ve taşıma zamanı

## VPN sunucuları

- Node ve tüneller aynı listede. **En yeni** sıralaması sunucunun eklenme tarihini kullanır. Kayıt tarihi bulunmayan eski sunucular tarihlilerin ardından görünür. Sunucunun yeniden bağlanması bu tarihi değiştirmez.
- Sunucuyu adıyla veya alan adıyla arayın. Karttaki tür etiketi, müşteri ve oturum sayıları listede görünür. İşlemler için kartın altındaki oku açın. **Sunucu ekle** menüsünden node veya tünel kurabilirsiniz.
- Ubuntu 22.04’te sistemin kurulu paketi ile çalışan VPN motoru farklı olabilir. Tünel alan adı eklerken panel, yeni ayarları ve geri dönüş ayarlarını çalışan motorla doğrular. Motor tanınmazsa veya doğrulama sırasında değişirse işlem durur.

## Müşteriler → Diğer → Sunucu erişimi

1. Müşterinin menüsünde **Sunucu erişimi** satırını açın. Seçili sunucuların adlarını, türlerini ve alan adlarını kontrol edin.
2. Tek tünel için yalnız o tüneli seçin. Birden çok sunucu için aynı listeden node ve tünelleri birlikte işaretleyin. Arama sırasında görünmeyen seçimler korunur.
3. **Tüm node’lar** ve **Tüm tüneller** ayrı ayrı veya birlikte kullanılabilir. Bu izinler sonradan eklenen uygun sunucuları da kapsar. Tüm node’lar seçimi ana paneli içermez.
4. **Kaydet** ile önceki ve yeni izinleri inceleyin. Onayladığınız seçim tek işlemde kaydedilir. Açık oturum varsa değişiklik çıkışa kadar bekler. Önceden verilmiş ana panel izninin korunduğu hesaplarda bu bilgi görünür.

## Müşteriler → Diğer → Sunucuya taşı

Hedef sunucuyu seçin. Taşıma önceki sunucu izinlerinin yerini alır. Müşterinin kullanıcı adı, parolası ve abonelik süresi korunur.

- **VPN kapanınca taşı** varsayılan seçenektir. Çevrimdışı müşteri hemen taşınır. Bağlı müşterinin tüm oturumlarını kapatması beklenir. Kısa kopmalar çıkış sayılmaz. **Taşıma bekleyenler** filtresinden isteği izleyebilir veya iptal edebilirsiniz.
- **Hemen taşı** yalnızca tek müşteri için sunulur. Onay ekranında erişimi kaldırılacak açık oturum sayısını kontrol edin. Onayla birlikte izinler değişir. Yeni izinlerin dışında kalan bağlantılar kesilebilir. Uzak node değişikliği ilk eşitlemede uygular. Müşterinin kişisel bağlantısından profilini yenilemesi ve yeni sunucuya bağlanması gerekebilir.

Durum doğrulanamazsa taşıma yapılmaz. Oturum veya hedef onay öncesinde değişirse seçimi yeniden inceleyin. Bazı eski ocserv sürümlerinde yeni oturumun başlangıç zamanı yalnızca dakika hassasiyetinde gelir. Bu durumda hemen taşıma için bir sonraki dakikayı bekleyin.

Güncellemeyi kurmak tek başına müşteri izinlerini veya sunucu rollerini değiştirmez.
