# v1.8.101 · Tek hazır sunucuyla cihaz kaydı

**Müşteriler → Diğer işlemler → Parolasız giriş** ekranında hesabın erişebildiği bir sunucu hazır olduğunda cihaz kaydına izin verebilirsiniz. Örneğin dört sunucudan yalnız biri hazırsa o sunucuyla başlayabilirsiniz. Diğer sunucular için bekleyen plan ve son tarih korunur.

## İlk telefon kaydı

1. Müşteri hazırken kimliğini doğrulayın. Müşterinin VPN parolasını bildiğinden emin olun. İzin verildiğinde kişisel kurulum sayfası artık VPN parolasını göstermez.
2. **10 dakikalık izin ver** seçeneğiyle tek bir kayıt açın. Müşteri kendi HTTPS kurulum sayfasında **Cisco** seçip VPN bilgilerini doğrular ve **Sertifika oluştur** düğmesini kullanır.
3. Şifreli `.p12` dosyasını ekranda verilen ayrı dosya parolasıyla Cisco’ya aktarın. Dosyayı ve parolayı paylaşmayın. Aktarımın ardından indirilen kopyayı ve panoyu temizleyin.
4. Aynı sayfadaki kişisel profili Cisco’ya aktarın. Sertifika seçimini otomatik bırakın. Eşitleme tamamlanınca hazır bir sunucu seçin. Profilde ilk sırada görünen sunucu henüz hazır olmayabilir.

## Diğer sunucular

- Henüz hazır olmayan sunucularda olağan parola girişi kullanılabilir. Profildeki diğer yetkili sunucular hazır olup eşitlemeyi tamamladığında aynı telefon sertifikası geçerli olur. Yeniden kayıt gerekmez. Sonradan farklı bir adres eklenirse kişisel profili güncellemek gerekebilir.
- Hiçbir yetkili sunucu hazır değilse kayıt açılamaz. Sertifika alınırken bu kontrol tekrarlanır. Hesap, parola, cihaz sınırı, taşıma, sunucu yetkisi ve iptal kontrolleri korunur.
- Kurulum kendiliğinden kayıt izni vermez veya yeni etkinleştirme planı oluşturmaz. Mevcut otomatik plan boşalan sunucularda ilerleyebilir. Dolu sunucuda elle geçişin son onayı açık oturumları keser. Bağlantıları korumak için bu onayı vermeyin.
- v1.8.100 ajanlarıyla cihaz kaydı ve sunucu başına onay akışı uyumludur. Bu özellik VPN motoru değişikliği gerektirmez.
