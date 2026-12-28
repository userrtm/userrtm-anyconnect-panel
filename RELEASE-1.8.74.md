# v1.8.74 · Node kurulumu ve müşteri yönetimi

## Mevcut paneli güncelleme

Önce güncel bir yedek al. Panel güncelleyicisi kurulumdan önce ayrıca yerel veri yedeğini doğrular ve yazılımın geri dönüş kopyasını hazırlar. Normal panel güncellemesinde yönetim ekranı kısa süre yenilenebilir. Çalışan VPN, mevcut adresler, tüneller, müşteri izinleri ve otomatik kurtarma ayarları korunur. Node güncellemeleri ve müşteri taşıma işlemleri yönetici seçimine bağlıdır.

Özel node izinlerini kullandıktan sonra bu izinleri uygulayamayan eski bir yazılıma dönüş engellenir. Veri yedeği geri yüklendiğinde bekleyen kurulumlar ve otomatik yedeğe geçiş tekrar başlatılmaz. Node’ların yeniden eşitlenmesini bekle.

## İlk node’u kurma

1. Yeni Ubuntu VPS’ine alan adının A kaydını yönlendir. Varsa AAAA kaydını da kontrol et. Sertifika doğrulaması için TCP 80, VPN için seçtiğin portun TCP ve UDP trafiğine izin ver. Node’un ana panelin HTTPS adresine erişebilmesi gerekir.
2. **VPN sunucuları → Node ekle** ile adı, domaini ve portu kaydet. Kayıt zaten varsa karttan **Kuruluma devam et** seç. Yeni kayıtlar için **Yalnız atanan müşteriler** seçili gelir. Mevcut genel node’lar olduğu gibi kalır.
3. **Kurulumu başlat** veya **Yeni kod oluştur** seç. **Komutu kopyala** ile komutu Termius’ta yeni VPS’in root terminaline yapıştır. Kod sorulunca **Tek kullanımlık kodu kopyala** ile kodu ayrı gir. Kodu komuta ekleme ve başkasıyla paylaşma. Kodu kullanmak için 15 dakikan var. Yeni kod önceki kodu iptal eder.
4. DNS ve portlar uygunsa sertifika işlemi başlar. İlk sertifika için iletişim e-postası istenebilir. SSL bekliyorsa DNS’i ve TCP 80’i kontrol ettikten sonra node’da `sudo any-node certificate` çalıştır. Karttan son iletişimi ve sertifika bitişini takip et.
5. Node **Hazır** olduğunda bir deneme hesabıyla hedef ağdan bağlantıyı kontrol et. Eşitleme günlüklerini node üzerinde `sudo journalctl -u userrtm-node-sync.service -n 40` ile görebilirsin.

## Müşteri ekleme, taşıma ve ayırma

- Karttan **Müşteri ekle** veya tüm sunucular için **Node erişimi** seç. Ara, filtrele, tek tek işaretle veya listedeki müşterilerin tümünü seç. Yeni hesapta da sunucuları belirleyebilirsin.
- Tek veya birden fazla sunucuyu seçebilirsin. **Tüm node’lar** gelecekte eklenen uzak node’ları da kapsar. Ana sunucu ayrı seçilir. Tünel izinleri korunur. Genel erişimli bir müşteriye özel atama yaparsan genel erişimi seçtiğin girişlerle sınırlanır.
- Önizlemede değişecek izinleri ve etkilenebilecek oturumları incele. Eşitlenmemiş oturum sayısı belirsiz olabilir. Önizleme iki dakika geçerlidir. Durum değişirse yeniden önizle. Bağlantı iznini kaldırmak ilgili açık oturumu sonlandırabilir.
- Kesinti riskini azaltmak için önce hedefi ekle, eşitlemeyi bekle ve müşterinin yeni hedefe bağlandığını doğrula. Ardından eski girişi kaldır. **Başka sunucuya taşı** kaynak iznini aynı işlemde kaldırır.
- **Yalnız bu node’dan ayır** hesabı korur. Son giriş kaldıysa önce başka bir giriş belirle. Tüm node’lar izninden tek node çıkarınca liste sabitlenir. **Node atamalarını temizle** tünelsiz müşteriyi genel VPN erişimine döndürür.
- Hesabın parolası, süresi, cihaz sınırı, trafik geçmişi ve kişisel bağlantısı korunur. Değişen adresi almak için müşteri kişisel bağlantısını yeniden açabilir. İçe aktarılmış bir profili yeniden yüklemek gerekebilir.

## IP veya domain değiştirme

Önce aynı VPS’teki node yazılımını v1.8.74 veya üzerine güncelle. **Durum ve araçlar → IP veya domain değiştir** ile hedef alan adını ve genel IPv4 adresini gir. **Geçişi hazırla** ile başlayan adres isteği bir saat geçerlidir. IP’yi sağlayıcıda ve adres kayıtlarını DNS hizmetinde yönetirsin. Panel bu hesaplarda değişiklik yapmaz.

- Aynı VPS’te domain değişiyorsa eski ve yeni adları sunucuya yönlendir. Panelin gösterdiği `sudo any-node add-domain` komutunu alan adı ve `--change-id` değeriyle birlikte aynen kopyalayıp node’da çalıştır. İki ad için sertifika hazır olduğunda **Doğrula ve uygula** seç. Eşitleme tamamlandıktan ve eski ada ihtiyaç kalmadıktan sonra `sudo any-node certificate --single` ile sertifika kapsamını daralt.
- Yalnız IP değişiyorsa domaini koru ve yeni IP’ye yönlendir. Eski IP’yi kaldırmak o IP’deki bağlantıları kesebilir. Bağlantılar bitene kadar eski adresi erişilebilir tut.
- **Yeni VPS’e kur** aynı node kaydını yeni makineye taşır. Canlı geçişte yeni bir domain tercih et. Aynı domaini erkenden yeni VPS’e yönlendirmek, onaydan önce henüz hesap bulunmadığı için yeni bağlantıları engelleyebilir. Eski oturumları kontrol et. Panel yeni makineyi doğrulayıp geçişi onayladıktan sonra eski kayıt anahtarını geçersiz kılar. Eski VPS’i hizmetten çıkarma sorumluluğu yöneticidedir.

DNS, TLS veya VPN doğrulaması başarısız olursa panel adresi değiştirmez. **İsteği iptal et** bekleyen geçişi kaldırır. Sağlayıcı ve DNS tarafında yaptığın değişiklikleri ayrıca geri alman gerekir.

## Takip ve bakım

Kartta müşteri ve oturum sayılarını, güncel hızları, bildirilen TLS ve DTLS bağlantılarını, günlük ve aylık trafiği görebilirsin. Trafik takibi ilk ölçümden sonraki sayaç farklarıyla başlar. Dönemler UTC’ye göredir. Güncel veri yoksa hız gösterilmez. Telegram sağlık bildirimleri etkinse bağlantı kaybı ve düzelme durumu mevcut bildirim kanalına iletilir.

**Node ayarları** ile adı değiştir, kartı sabitle veya desteklenen node’da bakımı başlat. Önce aktif veya yedek rolünü kaldır. Bakım yeni bağlantıları durdurur ve mevcut oturumları korur. **Toplu güncelle** yalnızca seçtiğin uygun node’ları güncelleme sırasına alır. Güncellenmiş node’ları tek tek doğrula.

**Otomatik yedeğe geçiş** başlangıçta kapalıdır. Genel erişime açık, eşitlenmiş iki hazır node’u aktif ve yedek olarak kaydettikten sonra açabilirsin. Aktif node’dan 65 saniyeden uzun süre haber alınamaz ve sağlıklı yedek 90 saniye içinde en az 15 saniye arayla üç bildirim yaparsa genel profilin sonraki sorguları yedek adrese yönelir. Özel atamalar aynı kalır. Açık oturumlar başka VPS’e taşınmaz. Geçişten sonra otomatik seçenek kapanır. Geri dönüşü yönetici yapar.
