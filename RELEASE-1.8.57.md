# UserrTM AnyConnect Panel v1.8.57

## Müşterilerde toplu yavaşlama

**Ayarlar → VPN sağlık takibi → Müşterilerde toplu yavaşlama** ekranında her tünel için çevrimiçi, veri aktaran, karşılaştırılan ve yavaşlayan hesap sayılarını görebilirsin. Tabloda güncel ve önceki medyan hızlar da bulunur.

- **Gözlemi başlat** ile sessiz izleme başlar. İlk öneri 24 saat. 1 dakika ile 365 gün arasında tam dakika, saat veya gün seçebilirsin. Bitiş zamanı sunucuya kaydedilir. Tarayıcıyı açık tutman gerekmez.
- **Gözlemi yeniden başlat** süreyi o andan itibaren yeniden sayar ve karşılaştırma geçmişini sıfırlar. **Gözlemi bitir ve uyar** ile süre dolmadan uyarı moduna geçebilirsin.
- Süre dolduğunda uyarı modu kendiliğinden başlar. Gözlemde görülen eski yavaşlamalar sonradan gönderilmez. Uyarı için yeni ölçümler gerekir.
- **Toplu takibi kapat** ile ölçüm durur, kısa süreli hesap sayaçları temizlenir ve bekleyen toplu hız bildirimleri iptal edilir. Önceki olayların 24 saatlik toplu kaydı korunur. Diğer sağlık uyarıları bağımsızdır.
- Yeni özellik kurulumda kapalıdır. Mevcut Telegram sağlık bildirimleri açıksa uyarı modunda aynı sohbete bildirim gönderilir. Sağlık bildirimlerini kapatırsan toplu takip de kapanır.

## Hangi durumda uyarı gelir?

Panel mevcut VPN oturumlarındaki gönderilen bayt farklarından hesap başına gerçekleşen indirmeyi hesaplar. Telefona uygulama yüklemen gerekmez. Ek indirme yapılmaz ve trafik içeriği incelenmez. Ölçüm telefonun azami hızını veya paket kaybını göstermez. Yavaşlamanın nedeni bu verilerden kesin olarak belirlenemez.

1. Yaklaşık 30 saniyelik aralıklarda, aynı tünelde bir hesabın birden çok cihazı birlikte sayılır. 0,05 Mbps altında kalan boşta sayılabilecek hesaplar karşılaştırmaya girmez. Eksik sayaç, yeniden bağlantı ve değişen tünel dikkate alınır.
2. Son 10 dakikada en az üç geçerli ölçüm gerekir. Önceki indirme hızlarının üst çeyrek değeri en az 1 Mbps olan hesaplar karşılaştırılır. Ölçüm sayısı, aynı tünelde en az üç karşılaştırılabilir hesap bulunan aralıkların toplamıdır.
3. En az üç hesabın karşılaştırıldığı bir tünelde, bunların en az üçte ikisi hem 0,60 Mbps altında hem de kendi referans hızının yarısında veya daha altındaysa ölçüm şüphelidir. Art arda üç şüpheli ölçüm bir uyarı oluşturur.
4. İki ölçüm üst üste grubun en az üçte ikisi 1 Mbps ve kendi referansının en az yarısına ulaştığında düzelme bildirilir. Boşta kalma veya ölçüm yokluğu iyileşme sayılmaz. Aynı tünelde tekrarlayan uyarılarda 15 dakikalık bekleme vardır.

Telegram'a yalnızca saat, tünel alan adı, olay türü ve toplu hız verileri gider. Karşılaştırma için sunucunun korumalı sağlık veritabanında geçici, takma kimlikli sayaçlar tutulur. Hız takibinde hesap adı, kullanıcı IP'si veya oturum çerezi kaydedilmez.

## Panel ve tünel sağlığı

- Birden çok tünel aynı anda rapor göndermeyi bırakırsa panel tek bir gecikme uyarısı üretir. Eksik rapor VPN kesintisi sayılmaz. Düzelme için etkilenen tünellerin yeniden rapor vermesi gerekir.
- Standart kurulumda sunucu yerel HTTPS yanıtını, sertifikayı, panel sürümünü ve panel veritabanına erişimi denetler. Bu denetim dış ağdan erişimi garanti etmez.
- **Paneli otomatik kurtarma** isteğe bağlıdır ve başlangıçta kapalıdır. Açılırsa önce başarılı bir yerel kontrol, ardından art arda üç yerel zaman aşımı ve son doğrulama gerekir. Sadece doğrulanan panel web sürecine yenileme komutu gönderilebilir. Saatte en fazla bir deneme yapılır. Yeniden devreye girmek için iki sağlıklı ölçüm gerekir.
- Ölçüm ve bildirimler IP adreslerini, müşteri izinlerini, VPN bağlantı sınırlarını ve otomatik VPN kurtarma ayarını değiştirmez. Güncelleme mevcut panelin yedekli güncelleme yolunu kullanır.
