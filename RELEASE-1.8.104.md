# v1.8.104 · Node için güvenli ve hemen geçiş

Yeni VPS hazır olduğunda panel iki seçenek sunar.

- **Güvenli geçiş** açık oturumların bitmesini bekler. Sunucular ekranını ve geçiş penceresini açık tutun. Pencereyi kapatırsanız bekleme durur, yeni VPS isteği saklanır.
- **Hemen geçir** eski ve yeni adresleri gösterir. **Kesintiyi kabul et ve geçir** onayından sonra panel eski VPS çevrimiçiyken de geçiş yapar. Oturumların kapanmasını ya da 65 saniye geçmesini beklemez.

Her iki seçenekte de panel hedefin hazır olduğunu, DNS kaydını ve TLS sertifikasını doğrular. Kaynak veya hedef kimliği değişirse yeniden onay gerekir. Müşteri atamaları, parolalar, abonelik süreleri ve cihaz sınırları korunur.

## Kurulum ve bağlantılar

Ana panelin güncellenmesi bekleyen bir geçişi başlatmaz. Bu özellik için mevcut Node ajanlarını veya VPN motorunu yeniden başlatmanız gerekmez.

Hemen geçişte açık oturumlar taşınmaz. Müşterilerin yeniden bağlanması gerekebilir. Eski VPS’in panel yetkisi geçişte iptal edilir. Eski bağlantılar ajanın sonraki eşitlemesine veya yerel yetki süresinin sonuna kadar devam edebilir. Geçişten sonra yeni sunucuda hesap eşitlemesini ve ilk bağlantıyı kontrol edin. Etkin veya yedek Node değiştirildiyse otomatik yedeğe geçiş ayarını da kontrol edin.
