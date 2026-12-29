# v1.8.87 · VPN kapandığında müşteri taşıma

## Nasıl kullanılır?

- Tek müşteri için **Müşteriler → Diğer → Sunucuya taşı** yolunu açın. Birden fazla müşteri için **Toplu erişim** ekranını veya node ve tünel kartlarındaki taşıma düğmelerini kullanın.
- Tek bir node, tek bir tünel veya izin vermek istediğiniz tünelleri seçin. **Kaydet** düğmesiyle hemen taşınacak, bekleyecek ve durumu doğrulanamadığı için işleme alınmayacak hesapları gözden geçirin. **Onaylıyorum** ile işlemi başlatın.
- **Taşıma bekleyenler** filtresinden müşterinin hedefini ve bekleme nedenini görebilirsiniz. **Taşımayı iptal et** mevcut izinleri korur. Hedefi değiştirmek için önce bekleyen isteği iptal edin.

## Açık VPN oturumları

Panel, çevrimdışı olduğu doğrulanan hesapları hemen taşır. Açık oturumu olan müşteriyi mevcut sunucusunda bırakır. Her kaynak sunucudan kullanıcı çıkışı kaydı geldikten sonra tüm oturumların kapandığını iki kez kontrol eder. Son kapanıştan itibaren en az sekiz saniye bekler. Uygulama zamanı, güncel oturum raporlarına ve denetim aralığına bağlıdır. Müşteri yeniden bağlanırsa kontrol tekrar başlar.

Kısa ağ kesintisi, zaman aşımı veya eksik rapor taşıma için yeterli olmaz. Hedef hazır değilse panel bekler. Hesap izinleri veya sunucu kaydı değişirse isteği iptal edip hedefi yeniden seçin. Yeni izinler uygulandığında müşterinin kişisel bağlantısından profilini yenilemesi gerekebilir.

## Güncelleme ve sınırlar

- Node üzerindeki çıkışları doğrulamak için ilgili node’da da v1.8.87 ajanı çalışmalı ve kapanış sırasında olay kaydı alınabilmelidir. Eski ajan, eksik günlük veya başka bir olay izleyicisi nedeniyle kapanış kanıtı alınamazsa taşıma bekler. Müşterinin çevrimdışı olduğu doğrulandığında isteği iptal edip yeniden taşıyabilirsiniz.
- Ubuntu 24.04’teki ocserv 1.2.4 için gerektiğinde geçici bir olay izleyicisi çalışır. Mevcut izleyici korunur. Taşıma işlemi VPN hizmetini yeniden başlatmaz.
- Erişim kaldırma, hesabı devre dışı bırakma, silme ve süre sonu kuralları geçerliliğini korur. Bu işlemler oturumu sonlandırabilir. Yazılım güncellemesi bekleyen istekleri korur. Veri yedeği geri yüklendiğinde eski taşıma istekleri yeniden çalıştırılmaz.
