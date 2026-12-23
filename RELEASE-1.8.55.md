# v1.8.55 · Bağlantı analizi, tünel trafiği ve yedek denetimi

Güncelleme mevcut bağlantı sınırlarını, tünel izinlerini, Telegram yedekleme sıklığını ve otomatik kurtarma tercihini korur. Hız uyarıları ilk kurulumda kapalıdır. Bu sürüm VPN servisini yeniden başlatmadan kurulabilir.

## VPN sağlık takibi

**Genel bakış** veya **Ayarlar** içinden **VPN sağlık takibi** bölümünü aç.

- **Bağlantı gecikmesi.** Her giriş için son 24 saatteki en uzun başarılı TLS kontrolünü ve yavaş ya da başarısız kontrol sayısını görebilirsin. İki saniye ve üzeri süren veya ikinci denemeye kalan bir kontrol bir kez sayılır. Panel son olay anındaki yerel TLS sonucunu, DNS ve sertifika hatalarını, diğer girişleri, sunucu yükünü ve varsa son 90 saniye içindeki tünel kaybını karşılaştırır. Bulgular neden hakkında ipucu verir. Yeterli kanıt yoksa neden belirsiz kalır.
- **Oturum kapasitesi.** Kalan yer hesabına bağlı oturumlar ve bağlantı aşamasındaki diğer işlemler girer. Panel kaydedilmiş son 24 saatin en yüksek eşzamanlı kullanımını gösterir. Oturum doluluğu, CPU veya RAM %80’e ulaştığında yoğunluk uyarısı, %95’e ulaştığında kritik uyarı görünür. TCP kuyruğunun en az sekiz olması da yoğunluk işaretidir. Kapasite tahmini yeterli veri birikince son yarım saatin altı adet beş dakikalık ortalamasından 30 dakika sonrasına yönelik doğrusal bir tahmin üretir. Ölçüm kesildiğinde veya sınır değiştiğinde tahmin bekler. Bu hesap bağlantı sınırını değiştirmez.
- **Tünel trafiği.** Bugünün ve içinde bulunulan ayın toplamları UTC takvimine göre hesaplanır. 1 GB, 1 milyar bayttır. WireGuard giriş ve çıkış sayaçlarının farkları toplanır. Ölçülen süre de gösterilir. Önceki sürümde kalan saatlik kayıtlar hesaba katılır. Eksik süreler, sayaç sıfırlamaları veya üç dakikayı aşan aralıklar için trafik uydurulmaz. Toplamlar kısmi olabilir.

## Telegram hız uyarısı

**Hız uyarılarını aç** düğmesi yalnızca sağlık bildirimleri açıkken kullanılabilir. Kayıtlı sohbet tünel alan adını, uyarının türünü ve zamanı alır. Müşteri adı, IP adresi veya oturum kayıtları gönderilmez.

Aynı sayıda etkin oturum varken en az 2 Mbps düzeyinde üç sağlıklı ölçümün ortanca değeri esas alınır. Tünel trafiği bu değere göre en az %75 düşerse ve üç ardışık ölçümde en az %20 ICMP kaybı veya gecikmiş TLS kontrolü görülürse uyarı oluşturulur. Aktif trafik 0,1 Mbps altındaysa değerlendirme bekler. İki sağlıklı ölçümde trafik önceki değerin en az yarısına döndüğünde düzelme bildirimi hazırlanır. Aynı tür uyarı için 15 dakikalık bekleme vardır. Bu ölçümler sunucular arasındaki tüneli kapsar. Telefonun internet hızını ayrıca ölçmek gerekir.

## Şifreli yedekler

Zamanlanmış veya elle oluşturulmuş her yeni şifreli Telegram yedeği sunucuda tekrar okunur. Arşiv, veritabanları, müşteri ayarları ve varsa WireGuard merkez kimliği denetlenir. Başarılı doğrulama yerel kurtarma kopyasını yeniler. Hata olursa önceki sağlam kopya korunur. Başka bir doğrulama kilidi tutarsa işlem kısa bir süre bekleyip bu turu atlayabilir. Telegram teslimatı ve yerel doğrulama sonuçları ayrı gösterilir.

Otomatik geri yükleme yapılmaz. Kurtarma için şifreli dosyayı sunucu dışında sakla. Arşiv parolasını ve arşive dahil edilmeyen özgün WireGuard merkez özel anahtarını ayrı ve güvenli bir yerde koru. [Geri yükleme ve başka bir makineye geçiş adımları](https://github.com/userrtm/userrtm-anyconnect-panel/blob/v1.8.54/RELEASE-1.8.54.md#başka-bir-makinede-kurtarma).

## Müşteri bağlantıları

**Müşteriler → müşteri ayrıntıları → Bağlantı kesintileri** ekranı ana sunucuda son yedi gün içinde görülebilen en yeni beş kapanışı gösterir. İstemcinin oturumu kapatması, sunucunun kapatması, istemcinin yanıt vermemesi, boşta kalma ve oturum süresi gibi nedenler VPN servisinin kayıtlarından gelir. Kapanış süresi varsa oturum kayıtlarıyla eşleştirilir. Günlük sınırlıysa veya eşleşme belirsizse bazı kapanışlar ya da nedenler görünmeyebilir.

Ayrıntılar yalnızca yetkili panel oturumunda, seçili müşteri için istek üzerine okunur. Ham günlük satırları, IP adresleri ve trafik sayaçları bu ekrana gönderilmez. Hesap silindiğinde o hesaba ait yerel kapanış geçmişi temizlenir.
