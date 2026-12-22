# v1.8.53 · VPN sağlık takibi ve Telegram uyarıları

**Genel bakış → VPN sağlık takibi** veya **Ayarlar → VPN sağlık takibi** üzerinden son ölçümlere ulaşabilirsin. Ölçümler otomatik WireGuard girişlerini yöneten ana sunucuda, mevcut tünel denetimi çalıştıkça toplanır. İlk kontrol tamamlanana kadar ilgili giriş ölçüm bekler. Üç dakikadan eski ölçümler güncelliğini yitirmiş olarak işaretlenir.

## Son 24 saat

Her girişin son TCP ve TLS süresi, deneme sayısı, sertifika bitiş tarihi, kontrol ve hata sayıları gösterilir. En yeni 100 olayda ilk belirtiyi, doğrulanmış uyarıyı ve düzelmeyi ayırt edebilirsin. Olay anındaki ana sunucu ölçümleri, bağlantı beklemelerinin kaynak kullanımıyla birlikte incelenmesini sağlar. Bu süreler müşterinin indirme hızını ölçmez.

| Durum | Bildirim eşiği |
|---|---|
| Girişe erişilemiyor | Art arda iki başarısız kontrol |
| TLS yavaş | Art arda iki başarılı kontrolde en az 2 saniye veya ikinci deneme |
| Giriş sertifikası | Bitişe en fazla 14 gün kalması veya süresinin dolması |
| Ana VPN servisi | Art arda iki ölçümde etkin olmaması |
| CPU veya RAM | Art arda üç ölçümde en az %90 |
| TCP kuyruğu | Art arda iki ölçümde en az 8 bekleyen bağlantı |
| Oturumlar | Art arda iki ölçümde bağlı ve diğer oturumların toplamının ortak sınırın en az %80’ine ulaşması |

Bir uyarı iki olumlu ölçümden sonra kapanır. Tek bir başarısız kontrolün ardından mevcut tünel denetimi girişi yeniden sınar. Yeni müşteri atamaları, girişin dışarıdan doğrulaması başarılı olduğunda yeniden açılır. İzleme özelliği VPN’i yeniden başlatmaz, bağlı müşterileri çıkarmaz ve yönlendirme, cihaz veya bağlantı sınırlarını değiştirmez.

## Telegram

Bildirimler kurulumda kapalıdır. **Bildirimleri aç** düğmesi mevcut yedekleme botunu ve sohbetini kullanır. Bot veya sohbet değiştirilirse yeniden onay gerekir. Otomatik yedekleme takvimi ayrı çalışır. İletiler UTC zamanını, uyarının türünü, varsa giriş alan adını ve kısa hata açıklamasını içerir. Müşteri adı, IP adresi, parola ve ham kayıt gönderilmez.

Aynı sorun 15 dakika içinde yeniden başlarsa yinelenen uyarılar sınırlandırılır. Sorun sürerse süre dolduktan sonra yeni bir olumsuz ölçümle bildirim tekrar gönderilir. Başarısız gönderimler beş dakika sonra yeniden denenir. Silinen girişlere veya önceki sohbete ait bekleyen uyarılar gönderilmez.

## İşletim notları

Takip, ana sunucudaki tünel zamanlayıcısına bağlıdır. Ana sunucu veya zamanlayıcı tamamen durursa buradan Telegram iletisi çıkamayabilir. Tam kesintileri saptamak için ayrı bir ağdan erişim kontrolü önerilir.

Ölçümler ve olaylar sonraki denetimlerde 24 saatlik pencereye göre temizlenir. Açık uyarı durumu ve bildirim tercihi yeniden başlatmalar arasında korunur. Bu sürüm izleme veritabanını müşteri yedeklerine eklemez. Eski bir sürüme dönülürse o sürümün yedekleme kodu yerel izleme dosyasını da arşivleyebilir.
