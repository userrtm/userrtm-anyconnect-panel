# UserrTM AnyConnect Panel v1.8.51

## Bir hesabı birkaç tünelde kullanma

**Müşteriler → Hesabı aç → İşlem menüsü → Müşteri tüneli** yolunu izle. Yeni müşteri eklerken aynı seçenekler formda bulunur.

- Tek bir giriş seçersen hesap yalnızca o tünelden bağlanabilir.
- **Birden fazla tünel** ile izin vereceğin girişleri işaretle. Sonradan eklenen tüneller bu seçime kendiliğinden dahil olmaz.
- **Tüm tüneller (gelecekler dahil)** ile mevcut ve ileride doğrulanan tüm otomatik WireGuard girişlerini açabilirsin. Bu izin ana sunucuya doğrudan giriş veya ayrı bir VPN sunucusu için geçerli değildir.
- **Genel VPN erişimi** hesabın tünel atamasını kaldırır. Özel girişler bu erişime kapalı kalır.

Aynı kullanıcı adı ve parola geçerlidir. Cihaz sınırı hesap genelinde korunur. Panel, bağlantının geldiği gerçek girişi denetler. Müşteri başka bir sunucu adresini elle yazsa da izin dışı bir tünelden bağlanamaz.

## Toplu erişim yönetimi

**Müşteriler** veya **VPN sunucuları** ekranında **Toplu tünel erişimi** seçeneğini aç. Müşterileri ve yapılacak işlemi seç. **Önizle** ile hangi hesapların değişeceğini, önceki ve yeni izinleri ve kapanabilecek oturum sayısını kontrol et. Onay kutusunu işaretleyip **Değişiklikleri uygula** düğmesine bas. Liste bu sırada değişirse yeniden önizle.

**Tünel erişimi ekle** mevcut seçimleri korur. **Tünel erişimini kaldır** ile tüm tünelleri kullanabilen bir hesabın iznini daraltırsan geriye kalan girişler sabit seçime dönüşür. Son tüneli kaldırmak için genel erişimi açıkça seçmen gerekir. Erişimi kaldırılan oturumlar kapatılır. İzinli girişlerdeki oturumlar korunur.

## Bağlantı ve izleme

Kişisel kurulum bağlantısı açıldığında panel izinli girişler arasında son kontrolleri olumlu olanlara öncelik verir. AnyConnect XML profiline yalnızca hesaba açık yedekler eklenir. Yeni adresler için kayıtlı XML profilini tekrar içe aktar. Otomatik geçiş istemci desteğine bağlıdır. OpenConnect'te gerekirse kurulum sayfasındaki yedek adresi ekleyip **Selected server** satırından seç.

**VPN sunucuları → Tünel müşterileri → Çevrimiçi** bölümünde, bağlantının geldiği girişe göre cihazları ve açık oturumların indirme ve yükleme miktarlarını görebilirsin. Eksik sayaçlar ayrıca belirtilir. Kapanan oturumlar bu görünümden çıkar. Hesabın toplam kullanımı müşteri kartında kalır.

## Güncelleme ve geri dönüş

Güncelleme mevcut müşteri kayıtlarını, tek tünel seçimlerini ve kişisel bağlantıları korur. Hiçbir hesap kendiliğinden tüm tünellere geçirilmez. Bir hesaba çoklu veya tüm tünel izni verildikten sonra bu izinleri okuyamayan eski sürümlere geri dönüş engellenir. Uyumlu bir yedek seç veya önce bu hesapların erişimini gözden geçir.
