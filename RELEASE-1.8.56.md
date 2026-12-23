## Süresi dolan hesaplar ve açık oturumlar

- Süresi dolmuş bir hesap yeni VPN bağlantısı kuramaz. Tünel ana sunucusu açık oturumları mevcut eşitleme döngüsünde denetler. Zamanlayıcı, önceki işlem bittikten yaklaşık 15 saniye sonra yeniden çalışır. Beş dakikalık genel tarama da sürer.
- Panel, kapatılan veya silinen hesabın oturumunun sonlandığını VPN servisinden doğrular. Yanıt alınamazsa işlemi yeniden dener. Kapatma onayı bekleyen hesaplar ayrıca belirtilir.
- Abonelik durumu ve bağlantı bilgisi ayrı gösterilir. Süresi biten hesap açık oturum bildirse bile yeşil görünmez. Bir hesaba bağlanamayan oturumlar ayrı sayılır. Tanınmayan bir oturum tek başına otomatik kapatma nedeni değildir.
- Müşteri ekranında kalan süreyi ve yönetici notunu görebilirsin. Notlar kişisel bağlantı ve kurulum bilgilerinde paylaşılmaz. İşlem geçmişine arama ve filtreler eklendi.

## Tünel kartları

- Sabitlediğin tüneller en üstte kalır. Diğerleri varsayılan olarak yeniden eskiye sıralanır. Atanan müşteri sayısına, çevrimiçi müşterilere veya sorunlara göre sıralayabilir, takma ad ya da alan adıyla arayabilirsin.
- Görünüm ayarlarından tünele takma ad ve isteğe bağlı müşteri hedefi verebilirsin. Gerçek alan adı görünür kalır. Hedef, doluluğu takip etmeye yarar. Bağlantı sınırlarını ve erişim izinlerini değiştirmez.
- Atanan ve çevrimiçi sayılarına dokunarak ilgili listeyi açabilirsin. WireGuard bağlantısı ve TLS denetimi ayrı gösterilir. Günlük ve aylık trafik, UTC saatine göre ölçülen toplam veridir. Eksik ölçüm sıfır olarak gösterilmez.
- Telefon ekranında kartlar ve menü daha az yer kaplar. Dört arayüz dili desteklenir.

## İsteğe bağlı Telegram bildirimleri

Ayarlar → VPN sağlık takibi → Abonelik ve oturum uyarıları bölümünden açabilirsin. Telegram bildirimlerinin etkin olması gerekir. Önümüzdeki 24 saatte süresi dolacak hesap varsa günde en fazla bir kez sayı gönderilir. Kapanmayan veya eşleşmeyen oturumlar ve düzelme iki kontrolden sonra bildirilir. Bu bildirimler müşteri adı, IP adresi, bağlantı veya not içermez. Bildirimler varsayılan olarak kapalıdır.

## Güncelleme

Panelin güncelleme ekranından yedek alarak yükle. Yeni denetim, süresi dolmuş veya silinmiş hesapların açık oturumlarını kapatabilir. Otomatik VPN kurtarma ayarı, sunucu bağlantı sınırı, cihaz izinleri ve mevcut müşteri bağlantıları korunur. Ayrı node kullanan kurulumlarda node tarafındaki değişiklikler için o makinedeki ajan ve trafik yardımcısı da birlikte güncellenmelidir.
