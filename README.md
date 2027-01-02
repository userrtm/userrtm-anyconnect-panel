# UserrTM AnyConnect Panel

**[Son kararlı sürüm](https://github.com/userrtm/userrtm-anyconnect-panel/releases/latest)**

Ubuntu VPS üzerinde OpenConnect (`ocserv`) sunucusunu ve müşteri hesaplarını web panelinden yönetir. Panel telefon ve masaüstüne uyumludur; açık/koyu tema sunar.

## v1.8.107 · Abonelikten telefon sertifikası

[Ayarlar → Abonelik](RELEASE-1.8.107.md) bölümünde mevcut ve yeni müşteriler için Cisco sertifika kaydını açabilirsiniz. Kurulumda kapalıdır. Kişisel bağlantı bu izinle telefon ekleme yetkisi verir. Bağlantıyı gizli tutun. Hazır sunucular ve mevcut erişim sınırları kullanılır.

## v1.8.106 · Ana VPN’de sertifikalı giriş

[Ana VPN ve yönetilen tüneller](RELEASE-1.8.106.md) için ilk etkinleştirmede eski Ubuntu ayarları denetlenir. Kesinti onayı, o sırada giriş yapanlar dahil aynı oturumlar için geçerlidir. Bekleyen bir bağlantı dahi varken boşta etkinleştirme yapılmaz.

## v1.8.105 · Sertifikalı giriş ve güncel sunucu seçimi

[VPS geçişinde sertifikalı giriş](RELEASE-1.8.105.md) için hedefin güncel durumu doğrulanır. Kişisel Cisco denemesinde yalnızca hazır, atanmış sunucular görünür. Tünel kartında müşteriye gösterilecek ad yönetici adından ayrı tutulur.

## v1.8.104 · Node için güvenli ve hemen geçiş

[Yeni VPS’e geçiş](RELEASE-1.8.104.md) sırasında açık oturumların bitmesini bekleyebilir veya kesinti riskini onaylayarak hemen geçebilirsiniz. Müşteri atamaları iki seçenekte de korunur.

## v1.8.103 · Android OpenConnect oturumlarının otomatik kapanması

[Tek cihazlı Node hesapları](RELEASE-1.8.103.md) için yanıt vermeyen telefonun oturumunu daha erken kapatır. Aktif bağlantılar ve cihaz sınırı korunur.

## v1.8.102 · Panel ve Node bağlantı kararlılığı

[Değişiklikler ve geçiş notları](RELEASE-1.8.102.md) panelde bekleyen HTTPS isteklerini, Node eşitlemesini ve oturum kontrollerini kapsar.

## v1.8.101 · Tek hazır sunucuyla cihaz kaydı

[Parolasız giriş](RELEASE-1.8.101.md) için hesabın erişebildiği bir sunucunun hazır olması yeterli. İlk kurulumda telefona sertifikayı ve kişisel Cisco profilini aktarın. Diğer sunucular hazır olup eşitlemeyi tamamladığında aynı sertifikayı kullanabilirsiniz.

## v1.8.100 · Sunucu bazında parolasız giriş

[Şimdi etkinleştir](RELEASE-1.8.100.md) ile tek sunucuyu seçip oturum sayısını inceleyebilirsiniz. Dolu sunucuda ikinci onay açık VPN bağlantılarını keser. Kesinti istemiyorsanız **Boşken etkinleştir** seçeneğini kullanın. Cihaz kaydı için ayrıca izin gerekir.

## v1.8.99 · Sunucu boşken sertifikayla girişi açma

Yönetici, [etkinleştirme adımlarını](RELEASE-1.8.99.md) izleyerek yalnızca seçtiği hesaba atanmış sunucular için 24 saatlik bir istek oluşturabilir. Güncellemeyi kurmak bu isteği başlatmaz. Her sunucu kendi oturumları bittikten sonra ayrı ayrı geçiş yapar. Cihaz kaydı için yine ayrıca izin gerekir.

## v1.8.98 · Telefonda sertifikayla giriş

İsteğe bağlıdır ve ilk kurulumda kapalıdır. Uyumlu sunucuları oturum yokken hazırladıktan sonra **Müşteriler → Parolasız giriş** üzerinden bir telefon için 10 dakikalık kayıt izni verebilirsiniz. Müşteri kendi Cisco kurulum bağlantısında kullanıcı adını ve VPN parolasını doğrular. İndirdiği şifreli sertifikayı dosya parolasıyla Cisco’ya bir kez aktarır. Ardından kişisel profilini içe aktarır. Panel, sonradan eklenen yetkili sunucularda da otomatik sertifika seçimini ister. Cisco uygulamasının davranışı telefon ve sunucu sürümüne göre değişebilir. Manuel sunucu ekleme bu ayarı taşımayabilir.

Önce [etkinleştirme koşullarını, iptali ve geri dönüşü](RELEASE-1.8.98.md) okuyun. Sertifika bir yıl geçerlidir. Dosya ile açma parolasının kopyasını alan birisi sertifikayı kullanabileceğinden bunları paylaşmayın. Aktarımdan sonra indirilen kopyayı silin.

## v1.8.97 · Kişisel yedek sunucular ve yerel yedekleme

**Müşteriler → Tek sabit sunucu** filtresinden bir hesap seçin. **Sunucu erişimi → Yedek ekle** ile mevcut birincil sunucuyu koruyarak ikinci bir sunucuya erişim verebilirsiniz. Onay vermediğiniz hesaplara erişim eklenmez. Arıza doğrulandığında yedek, kişisel profil yeniden alındığında öne çıkar. Açık oturumlar taşınmaz. Node kapasitesi, izleme ekranları ve güncelleme öncesi yedeklemeyle ilgili ayrıntılar için [sürüm notlarını](RELEASE-1.8.97.md) inceleyin.

## v1.8.96 · Node geçişi, panel performansı ve güvenli kurtarma

Kapalı bir VPS’in yerine yeni sunucu eklerken mevcut Node kaydını kullanın. Atamalar korunur. Kayıt kodunu yenileme, eski güncelleyicilerle yedekleme, bağlantı denetimi ve yoğun müşteri listelerinde performans iyileştirildi. Bayi entegrasyonları için silme ve ağ ayarı yetkilerindeki değişiklikleri [sürüm notlarında](RELEASE-1.8.96.md) inceleyin.

## v1.8.95 · Yüksek müşteri sayısında yedekleme ve yarım kalan güncellemeler

Müşteri ayar dosyaları için yedek kapasitesi artırıldı. Geri yüklemeden önce mevcut verilerin yedeklenebilirliği denetlenir. Yarım kalan yazılım güncellemelerinde kurulu dosyaların tutarlılığı kontrol edilir. İlk geçişte kesinti korumasını kullanmak için v1.8.95 etiketli kurucuyu `--panel` seçeneğiyle çalıştırın. [Sürüm notları](RELEASE-1.8.95.md)

## v1.8.94 · Yönetici oturumları, Node eşitlemesi ve yedekleme sırasında VPN erişimi

Yönetici adı veya parolası değiştiğinde o hesaba ait eski oturumlar kapanır. Kalıcı şifreleme anahtarı korunur. Node geçici HTTP hatasıyla açık yetki reddini ayırır. Yedekleme ve toplu süre bitişi sırasında yeni VPN girişlerinin bekleme süresi azaltılır. Güncellemeden sonra yöneticiler yeniden giriş yapmalıdır. [Sürüm notları](RELEASE-1.8.94.md)

## v1.8.93 · Panel ve abonelik açılışı, sunucu listesi ve node girişi

Müşteri listesi açılırken servis kontrolleri, kişisel bağlantı açılırken trafik bilgileri beklenmez. **Sunucu erişimi** mevcut listeyi hemen gösterir. Düzenleme güncel izinler doğrulanınca açılır. Uygun eski node’larda kullanıcı adı ve parola için tek forma geçiş yönetici onayı gerektirir. [Sürüm notları](RELEASE-1.8.93.md)

## v1.8.92 · Çevrimdışı müşteri taşıma

**VPN kapanınca taşı** seçildiğinde çıkış nedeni kayda geçmemiş olsa bile panel, tüm oturumların kapalı kaldığını güncel raporlarla doğrulayarak taşıma işlemini tamamlar. Node müşteri listesinde bekleme nedenini görebilirsiniz. Açık Cisco ve OpenConnect kurulum sayfaları, yetki değiştikten sonra yeni sunucuyu gösterir. [Sürüm notları](RELEASE-1.8.92.md)

## v1.8.91 · Bağlantıyı kesmeden sunucu erişimi ekleme

**Müşteriler → Diğer → Sunucu erişimi** bölümünde mevcut izinleri seçili bırakıp yeni node veya tünel ekleyin. Panel onayladığınız ek izinleri hemen kaydeder. Müşteri VPN’i kapatmadan bağlı kalır. Uzak node yeni izni ilk eşitlemede alır. [Sürüm notları](RELEASE-1.8.91.md)

**Sunucuya taşı** ekranında tekli ve çoklu hedef listelerinde node ve tüneller artık birlikte görünür. Birden fazla node veya node ve tünel karışımı seçilebilir.

## v1.8.90 · Tek sunucu listesi ve müşteri erişimi

Node ve tünelleri eklenme sırasıyla tek listede görün. **Müşteriler → Diğer → Sunucu erişimi** ile bir veya daha fazla sunucu seçin. **Sunucuya taşı** işleminde müşteri VPN’i kapatana kadar bekleyebilir veya hemen taşıyabilirsiniz. [Sürüm notları](RELEASE-1.8.90.md)

## v1.8.89 · Aynı VPS’te tünel ve node dönüşümü

Uygun sunucunun kartından dönüşüm kodu alın. Karşı rolün kurulum komutu mevcut kaydı tanır, oturumları kontrol eder ve yedek alır. Yeni rolün çalıştığı doğrulanınca müşteri izinlerini aynı adrese aktarır. [Sürüm notları](RELEASE-1.8.89.md)

## v1.8.88 · Ortak sunucu seçimi

Müşteri eklerken ve taşırken tüneller ve node’lar adlarıyla aynı listede görünür. Cihaz sınırı 1 ile başlar ve elle değiştirilebilir. **VPN sunucuları → Sunucu ekle** menüsünden kurulum türünü seçin. [Sürüm notları](RELEASE-1.8.88.md)

## v1.8.87 · VPN kapandığında müşteri taşıma

**Müşteriler → Diğer → Sunucuya taşı** veya **Toplu erişim** ile tek bir node, bir tünel veya birden fazla tünel seçin. Panel çevrimdışı hesapları hemen taşır. Bağlı müşterinin izinleri, VPN’i kapattığı ve tüm oturumların bittiği doğrulanana kadar korunur. **Taşıma bekleyenler** filtresinden hedefi inceleyebilir ve isteği iptal edebilirsiniz. Node üzerindeki çıkışları doğrulamak için ilgili node ajanını da v1.8.87’ye güncelleyin. [Taşıma adımları ve sınırlar](RELEASE-1.8.87.md)

## v1.8.86 · Node ve tünel yönetimi

Node ve tünel kartları aynı bölümde yer alır. Müşterileri bir node’a, tek bir tünele veya seçtiğiniz tünel grubuna toplu taşıyabilirsiniz. [v1.8.86 sürüm notları](RELEASE-1.8.86.md)

## v1.8.85 · Test anahtarları ve süresi dolan profiller

**Müşteri ekle** menüsünde 1 veya 2 saatlik test hesabı açabilir, kullanıcı adı ve parolayı birlikte oluşturabilirsiniz. **Ayarlar → Süresi dolan profiller** bölümünde elle silmeyi veya sürenin bitiminden 3 ya da 7 gün sonra çöp kutusuna taşımayı seçebilirsiniz. Başlangıçta elle silme geçerlidir. [İşleyiş ve sınırlar](RELEASE-1.8.85.md)

## v1.8.84 · Mobil müşteri işlemleri ve tek onay

Telefon ekranında seçtiğiniz müşterinin altında **Link, QR, Cihaz, Süre ve Diğer** düğmeleri açılır. Notlara ve bağlantı geçmişine **Diğer → Müşteri ayrıntıları** yoluyla ulaşabilirsiniz. Tünel ve node işlemlerinde onay kutuları kaldırıldı. Kaydettiğinizde değişikliği inceleyip onaylayabilir veya seçimlerinizi koruyarak geri dönebilirsiniz. [Kapsam ve sınırlar](RELEASE-1.8.84.md)

## v1.8.83 · iPhone tünel düzeltmesinin kurulumu

Panelin dosya izinlerinden kaynaklanan 503 hatası giderildi. **Ayarlar → Güncelleme ve geri alma → iPhone tünel videosu** bölümünden düzeltmeyi kurabilir ve aynı yerden geri alabilirsiniz. Açık bağlantılar mevcut motorla devam eder. [Kurulum ve doğrulama](RELEASE-1.8.83.md)

## v1.8.82 · iOS tünellerinde geciken DTLS yanıtları

Ana sunucuda **Ayarlar → Güncelleme ve geri alma** bölümünden yeni iOS tünel oturumları için ek DTLS yoklamasını etkinleştirebilir veya geri alabilirsiniz. Panel güncellemesi bu seçeneği otomatik açmaz. [Uyumluluk, etkinleştirme ve ölçümler](RELEASE-1.8.82.md)

## v1.8.81 · Müşteri araçları ve sunucu kapasitesi

Müşteriler → Müşteri araçları ekranından birden çok hesabın süresini, durumunu, cihaz limitini ve grup bilgilerini yönetin. Ücret sekmesinde paket farkını hesaplayın. VPN sunucuları → Güncellemeler ve kapasite ekranında Node ajanlarının durumunu ve tahmini boş oturum sayısını karşılaştırın.

[İşlem sınırları, geri alma ve kapasite hesabı](RELEASE-1.8.81.md)

## Sürüm 1.8.80 · Şifreli panel yedeği ve VPS taşıma

[Ayrıntılı taşıma ve geri dönüş adımları](RELEASE-1.8.80.md)

Panelin yönettiği WireGuard hub kimliğini şifreli taşıma paketine ekleyin. Aynı sürümdeki boş hedefte paketi önce deneme amaçlı yükleyip veri sayılarını karşılaştırın. Ayarlarda disk uyarılarını, yazılım yedeklerinin saklama seçeneklerini ve her Telegram hedefine ait teslimat geçmişini görebilirsiniz.

## Sürüm 1.8.79 · Ubuntu uyumluluğu ve kurulum

[Ubuntu uyumluluğu ve laboratuvar denemeleri](RELEASE-1.8.79.md)

Ubuntu 22.04, 24.04 ve 26.04 amd64 üzerinde ana panel kurulumu ve yükseltme sınandı. 22.04’teki eski 1.1.3-1 paketi için temiz kurulum artık doğrulanmış ocserv 1.6.1 kullanır. Mevcut VPN motoru güncelleme sırasında korunur. Ubuntu 26.04’te dağıtımın motoru kullanılır ve özel motora otomatik geçiş kapalıdır.

v1.8.78 için hazırlanan aşağıdaki değişiklikler v1.8.79 ile birlikte dağıtılır.

## Sürüm 1.8.78

[Kuruluma devam etme, SSH menüsü ve güvenli panel portu geçişi](RELEASE-1.8.78.md)

## Sürüm 1.8.77

[Mobil video ve bağlantı koruması](RELEASE-1.8.77.md)

## Sürüm 1.8.76

[Ubuntu 22.04 ve 24.04 için Node motoru](RELEASE-1.8.76.md)

## Sürüm 1.8.75

[Node motor yönetimi](RELEASE-1.8.75.md)

## Sürüm 1.8.74

[Node kurulumu, adres değişikliği ve müşteri yönetimi](RELEASE-1.8.74.md)

**VPN sunucuları** bölümünde yeni bir node kurabilir, müşterileri tek tek veya toplu seçebilir, IP ya da alan adı değişikliğini doğrulayıp uygulayabilirsin. Mevcut atamalar korunur. Otomatik yedeğe geçiş başlangıçta kapalıdır.

## Sürüm 1.8.73

[Video ve MTU testi](RELEASE-1.8.73.md)

Çevrimiçi müşterinin girişinde **Ölç → Video ve MTU testi** ile veri akışını ve farklı paket boyutlarına gelen yanıtları karşılaştırın. Panel güncellemesi çalışan VPN sürümünü korur. iPhone için uyarlamalı aktarım ayrı bir sunucu denemesi olarak sunulur.

## Sürüm 1.8.72

[iPhone bağlantısı ve OpenConnect kurulumu](RELEASE-1.8.72.md)

OpenConnect’te istediğiniz adresin yanındaki **Profil ekle** düğmesini kullanın. Toplu indirme bölümü kaldırıldı. Cisco’da toplu içe aktarma korunuyor.

iPhone’dan veri geldiği hâlde telefona veri dönmediğinde, yeni `1.6.1-mobile-recovery` derlemesi dönüş yolunu denetler. Yanıt gelmezse veriyi aynı oturumun TLS bağlantısından gönderir. VPN sunucusu için ayrı bir bakım işlemi gerekir. Panel güncellemesi çalışan VPN hizmetini değiştirmez.

## Sürüm 1.8.71

[Tünel seçimi ve profil kurulumu](RELEASE-1.8.71.md)

Kişisel abonelik sayfasında bir tünel seçebilir veya hesabınıza açık tüm tünelleri tek XML dosyasıyla ekleyebilirsiniz. Cisco mobil profilinde seçtiğiniz tünel etkin olarak işaretlenir. OpenConnect’te dosyayı açıp tünelleri onaylayın. Eski adres görünüyorsa **Connect → Selected server** bölümünden yeni adresi seçin.

## Sürüm 1.8.70

[Abonelik ve uygulama kurulum ekranları](RELEASE-1.8.70.md)

Abonelik bilgileri ana sayfada kalır. Kurulum için **Cisco Secure Client (AnyConnect)** veya **OpenConnect** seçin. OneConnect seçeneği geçici olarak kaldırıldı. Kişisel kurulum ekranında kayıtlı VPN parolası doğrudan görünür. Bağlantıyı yalnızca hesap sahibiyle paylaşın.

## Sürüm 1.8.69

[Toplu müşteri taşıma, ayırma ve güvenli tünel silme](RELEASE-1.8.69.md)

Kaynak tünel kartında **Taşı veya ayır** ile müşterileri seçin. Diğer tünel izinlerini koruyarak seçtiğiniz müşterileri taşıyabilir veya yalnızca bu tünelden ayırabilirsiniz. Doğrudan atamaları temizledikten sonra tüneli genel erişime açmadan ayarlardan silebilirsiniz.

## Sürüm 1.8.68

[Uzun ekran kilidi, video aktarımı ve geri dönüş](RELEASE-1.8.68.md)

İsteğe bağlı `--mobile` derlemesi, iOS ve OneConnect için tüneli daha erken yoklar ve yanıtsız kalan kontrol bağlantısına sınırlı ek süre verir. UDP dönüşü durursa veri aktarımını daha erken TCP’ye taşır. Sunucuda etkinleştirmek ayrı bakım gerektirir.

## Sürüm 1.8.67

[iPhone ekran kilidi ve OneConnect giriş uyumluluğu](RELEASE-1.8.67.md)

İsteğe bağlı `--sleep` derlemesi ocserv 1.6.1 için #808 düzeltmesini ve OneConnect’in iki adımlı girişini birlikte içerir. Panel güncellemesi bu derlemeyi etkinleştirmez. Deneme için önceki sürümün onaylanmış olması ve bakım sırasında bağlı kullanıcı bulunmaması gerekir.

## Sürüm 1.8.66

[iPhone oturum ölçümü, hesap bazında TCP denemesi ve OneConnect uyumluluğu](RELEASE-1.8.66.md)

Çevrimiçi listesinde **Ölç** ile trafik yönlerini, TCP sayaçlarını ve büyük paket yanıtlarını karşılaştırabilirsiniz. OneConnect için iki adımlı giriş seçeneği ayrı bir ocserv derlemesi ve kontrollü bakım gerektirir. Panel güncellemesi çalışan VPN hizmetini değiştirmez.

## Sürüm 1.8.65

[iPhone bağlantı yardımı ve kontrollü ocserv geçişi](RELEASE-1.8.65.md)

OneConnect takılırsa iPhone ve iPad’de aynı sunucu ve portla Cisco kurulumuna geçilebilir. Normal panel güncellemesi çalışan VPN sürümünü korur. Ayrı bakım komutları yerel yedek alır, beş veya daha fazla girişin ayarlarını denetler ve onaylanmayan 1.6.1 denemesini on dakika sonra geri almayı dener.

## Sürüm 1.8.64

[ocserv 1.6.1 uyumluluğu ve geçiş kontrolü](RELEASE-1.8.64.md)

Panel 1.3.0 ile çalışmaya devam eder. ocserv 1.6.1 için ortak UDP portunu, sanal sunucu ayarlarını ve yeniden bağlanan oturumları işler. Panel güncellemesi ocserv sürümünü değiştirmez. Aday sürümü kurmadan önce yapılandırmayı geçici bir kopya üzerinde denetleyebilirsiniz.

## Sürüm 1.8.63

[iPhone bağlantı profili ve otomatik mağaza seçimi](RELEASE-1.8.63.md)

Cisco’yu iPhone’da kullanıyorsanız abonelik sayfasındaki kişisel profili bir kez içe aktarabilirsiniz. Birden fazla girişe izin veren aboneliklerde iOS kurulumu son sağlık ölçümlerini dikkate alır. Kayıtlı giriş yetkileri ve Android sırası korunur.

## Sürüm 1.8.62

[Abonelik bilgileri ve VPN seçenekleri tek ekranda](RELEASE-1.8.62.md)

Abonelik sayfasında kurulum adımlarını görmek için doğrudan uygulamanın adına dokun. Sağ üstteki **Auto** telefonun temasını izler. Ay simgesi koyu, güneş simgesi açık temayı seçer.

## Sürüm 1.8.61

[Gündüz ve gece temalı abonelik sayfası](RELEASE-1.8.61.md)

Abonelik sayfası telefonunun açık veya koyu temasına otomatik uyum sağlar. Kişisel bağlantında kalan süreyi, kullanılan trafiği ve bağlı cihazları görebilirsin. **Yardım** düğmesi destek için kime yazacağını gösterir.

## Sürüm 1.8.60

[Clavister OneConnect ile kolay profil kurulumu](RELEASE-1.8.60.md)

Abonelik sayfasında **Clavister OneConnect** seç. Profil düğmesi sunucuyu ve portu OneConnect’e aktarır. Kişisel bağlantıda kullanıcı adını panoya kopyalamayı dener. İlk girişte parolayı ayrı düğmeden kopyalayabilirsin. OneConnect profil bağlantısı ve QR kodu giriş bilgilerini içermez. Profil ekleme ve VPN izni cihazda onaylanır.

## Sürüm 1.8.59

[Mobil panel ve kişisel abonelik ekranı](RELEASE-1.8.59.md)

Ayarlar içinde arama yapabilir ve her seferinde bir bölüm veya müşteri profili açabilirsin. Hız geçmişi **Ayarlar → Hız takibi** altında. Yeni müşteri için Türkmence ve Rusça paylaşım seçenekleri var. Kişisel bağlantıya sahip olanlar oturum durumunu, cihaz sınırını, bildirilen modelleri ve son gözlenen aktarımı görebilir. Bağlantıyı gizli tut. Yeni cihaz sınırı bildirimi isteğe bağlıdır.

## Sürüm 1.8.58

[Tünel hız geçmişi ve DNS teşhisi](RELEASE-1.8.58.md)

**Ayarlar → VPN sağlık takibi → Müşterilerde toplu yavaşlama → Tünel geçmişi ve hassasiyet** bölümünde tüneli seçerek 24 saatlik hız grafiğini ve şüpheli ölçümleri görebilirsin. Standart ayarda en az üç, hassas ayarda en az iki hesap karşılaştırılır. Güncelleme mevcut gözlemin bitiş saatini korur.

## Sürüm 1.8.57

[Toplu yavaşlama takibi ve panel sağlığı](RELEASE-1.8.57.md)

**Ayarlar → VPN sağlık takibi → Müşterilerde toplu yavaşlama** bölümünde gözlem süresini seçebilirsin. Önerilen süre 24 saat. Bu süre boyunca yeni uyarılar sessiz kalır. Sonrasında aynı tünelde birden fazla hesabın indirme hızı birlikte düşerse panel bunu bildirir. Tünel raporlarının gecikmesi ve yerel panel erişim sorunları ayrı gösterilir.

## Sürüm 1.8.56

[Oturum denetimi ve kompakt tünel kartları](RELEASE-1.8.56.md)

Süresi dolan müşterilerin açık oturumları yeniden kontrol edilir. Tünelleri adlandırabilir, sabitleyebilir ve müşteri sayısına göre sıralayabilirsin. **Ayarlar → VPN sağlık takibi** bölümünden isteğe bağlı abonelik uyarılarını açabilirsin.

## Sürüm 1.8.55

[Bağlantı analizi, tünel trafiği ve yedek denetimi](RELEASE-1.8.55.md)

**VPN sağlık takibi** bölümünde gecikme belirtilerini, oturum tahminini ve her tünelin günlük ve aylık trafiğini görebilirsin. Hız düşüşleri için Telegram uyarılarını ayrıca açabilirsin. Yeni şifreli yedekler otomatik denetlenir. **Müşteriler** bölümünde bir hesabın son bağlantı kapanışlarını inceleyebilirsin.

## Sürüm 1.8.54

[Kontrollü kurtarma ve tünel performansı](RELEASE-1.8.54.md)

**VPN sağlık takibi** ekranında tünel hızını, ölçülen paket kaybını ve yedi günlük geçmişi görebilirsin. Mevcut Telegram sohbetine test bildirimi gönderebilir ve son şifreli yedeği canlı verileri değiştirmeden doğrulayabilirsin. İsteğe bağlı otomatik kurtarma tüm yönetilen girişlerde zaman aşımı doğrulandığında ve ana sunucuda açık oturum bulunmadığında devreye girer.

## Sürüm 1.8.53

[VPN sağlık takibi ve Telegram uyarıları](RELEASE-1.8.53.md)

**Genel bakış → VPN sağlık takibi** bölümünde otomatik tünellerin son 24 saatteki bağlantı sonuçlarını, TLS yanıt süresini ve sertifika bitiş tarihini görebilirsin. İşlemci, bellek, TCP kuyruğu ve ortak oturum sınırı da izlenir. İstersen uyarıları ve düzelme bildirimlerini mevcut Telegram yedekleme sohbetine gönderebilirsin.

## Sürüm 1.8.52

[Ana VPN sunucusunun ortak bağlantı sınırı](RELEASE-1.8.52.md)

**Ayarlar → VPN bağlantı teşhisi → Bağlantıyı test et** bölümünde ana sunucunun ortak oturum sınırını kontrol edebilirsin. Yönetici onayıyla 16’dan 64’e veya 100’e, 64’ten 100’e yükseltebilirsin. Güncelleme tek başına bu ayarı değiştirmez.

## Sürüm 1.8.51

[Tek, birden fazla veya tüm tünellere erişim](RELEASE-1.8.51.md)

**Müşteriler → Müşteri tüneli** üzerinden hesabın kullanabileceği girişleri seçebilirsin. **Toplu tünel erişimi** ekranında değişiklikleri önizle. **Tüm tüneller (gelecekler dahil)** seçeneği yeni doğrulanan otomatik girişleri de kapsar. Mevcut müşteri atamaları güncellemeyle değişmez.

## Sürüm 1.8.50

[Müşterileri yeniden seçmeden giriş IP’sini veya VPS’i değiştirme](RELEASE-1.8.50.md)

**VPN sunucuları → Tünel ayarları → Giriş IP’sini değiştir** bölümünde mevcut otomatik tünelin IPv4 adresini güncelleyebilir veya yeni bir VPS için kayıt anahtarı oluşturabilirsin. Alan adı, müşteri atamaları, erişim kuralları ve varsayılan tünel seçimi korunur.

## Sürüm 1.8.49

[TLS yanıt süresi ve VPN bağlantı sınırları](RELEASE-1.8.49.md)

**Ayarlar → VPN bağlantı teşhisi** bölümünde tüneli seçip bağlantıyı test edin. Panel TCP ve TLS denemelerinin toplam süresini, deneme sayısını ve ana sunucunun bağlantı sınırlarını gösterir.

## Sürüm 1.8.48

[VPN bağlantı beklemeleri ve panel performansı](RELEASE-1.8.48.md)

Yeni bağlantılarda oturum kontrolleri ile panel sorgularının birbirini bekleme süresi azaltıldı. **Ayarlar → VPN bağlantı teşhisi** bölümünde ana sunucunun TCP kuyruğunu ve ocserv görev sayısını görebilirsiniz.

## Sürüm 1.8.47

[VPN bağlantı kurtarma ve yerel TLS denetimi](RELEASE-1.8.47.md)

**VPN sunucuları → Yeniden kontrol et** ile dış bağlantıyı ve zaman aşımında ana sunucunun yanıtını denetleyin. Yerel sorun tekrarlanırsa **Ana VPN servisini yeniden başlat** seçeneği ek kontrollerden sonra çalışır. Onay verirseniz ana sunucudaki tüm VPN oturumları kesilebilir. Güncelleme ve olağan denetimler bu işlemi kendiliğinden başlatmaz.

## Sürüm 1.8.46

[Panel performansı ve tünel bağlantı kontrolü](RELEASE-1.8.46.md)

Müşteri listesi kapalı kartların ayrıntılarını açıldıklarında hazırlar. **VPN sunucuları** bölümünde hata veren yönetilen girişin kartından **Yeniden kontrol et** düğmesini kullanabilirsiniz. Tekrarlanan TLS zaman aşımında panel, dış giriş sonucuyla birlikte ana sunucudaki yerel kontrol sonucunu da gösterir. Yeni müşteri ataması için dış bağlantının doğrulanması gerekir.

## Sürüm 1.8.45

[Tünel girişlerinde TLS kontrolü ve otomatik toparlanma](RELEASE-1.8.45.md)

Panel yeni bir bağlantıyı doğrularken TLS yanıtı gecikirse aynı giriş adresini daha küçük TCP parçalarıyla yeniden dener. Önceden doğrulanmış bir tünelde ilk geçici zaman aşımı sarı uyarı olarak görünür. Doğrulama başarılı olduğunda hem sunucu kartı hem de açık müşteri formu güncellenir.

## Sürüm 1.8.44

[Gün ekleme, cihazların bağlı olduğu sunucular ve oturum seçimi](RELEASE-1.8.44.md)

**Müşteriler** bölümünde müşteriyi açın. **Süre → Gün ekle** ile kalan süreyi koruyarak aboneliği uzatın. **Cihaz geçmişi (Clients) → Açık oturumlar** altında her bağlantının sunucusunu kontrol edin. **⋯ → Cihaz sınırı** ile sınırı düşürürken yalnızca kapatmak istediğiniz fazla oturumları işaretleyin.

## Sürüm 1.8.43

[Trafik geçmişi, Telegram yedekleri ve kararlı güncellemeler](RELEASE-1.8.43.md)

Panel, kaldırılan VPN sunucularının son bildirdiği trafiği müşteri toplamlarında tutar. Telegram yedekleme bölümünde son başarılı gönderim, son hata ve sıradaki otomatik yedek zamanı görünür. Çevrimiçi güncellemelerde yayın etiketi, o sürümün ana dal testleri ve paket sürümü doğrulanır.

## Sürüm 1.8.42

[DNS ayarları ve güncelleme notları](RELEASE-1.8.42.md)

Özel DNS tüneli yönetimi kaldırıldı. Genel AdGuard DNS ön ayarı, elle DNS girişi ve akıllı DNS korunur. Kişisel kurulum sayfasında kalan süre, kullanılan trafik ve OpenConnect’te seçilecek sunucu görünür.

## Sürüm 1.8.39

### Yeniden bağlantı ve sunucu güncellemesi

- Panel ve yönetilen VPN sunucusu farklı occtl sürümlerinin bildirdiği oturum başlangıç zamanlarını tanır. Kapanış bildirimi kaybolduğunda güncel oturum listesi ve bekleme süresi esas alınır. Bir müşterinin eksik zaman bilgisi diğer müşterilerin boşalan cihaz haklarını engellemez. Belirsiz kayıtlar üzerinden bağlantı kesilmez.
- Sunucu güncellemesinde panel, aynı işlem için kurulum onayı, geçerli sertifika, çalışan VPN ve güncel hesap eşitlemesi bekler. Bu sırada **VPN ve hesap eşitlemesi doğrulanıyor** yazısını gösterir. Hata bildiren işlem başarılı sayılmaz.
- Tünel eşitlemesi özel MTU, DNS ve rota ayarlarını alan adına göre korur. İlk eşitlemede genel ayardan farklı değerler özel ayar kabul edilir. Yönetilen VPN sunucusunda `any-node certificate` yeniden çalıştırılırsa ana sertifika ve anahtar yolları değiştirilir. Bu elle yapılan işlem VPN hizmetini yeniden başlatır.
- Müşteri adı tekrar kullanıldığında eski sekmeden gönderilen süre, cihaz sınırı, parola ve hesap durumu değişiklikleri reddedilir. Otomasyon için kullanılan `/api/v1` sözleşmesi korunur.

### Akıllı DNS ve yedekten dönüş

Akıllı DNS ayarları değiştirilirken önceki DNS adresleri saklanır. Hata olursa önceki ayarlar, yönlendirme kuralları ve hizmet durumu geri yüklenir. Yedekten dönüşte Akıllı DNS durumu da uygulanır. Etkinse TCP ve UDP dinleyicileri ile yönlendirme denetlenir.

v1.8.39 çalışırken mevcut müşteri dosyası, cihaz sınırı veya veritabanı bozulursa doğrulanmış yedekten dönüş için önce eski verinin yerel kopyası alınır. Kopya doğrulanamazsa işlem durur. `/var/lib/ocserv-panel/backups/` içindeki `.quarantine` dosyası sunucuda korunan şifresiz ve hassas bir kurtarma kopyasıdır. Telegram'a gönderilmez ve normal yedek olarak yüklenemez. Paylaşmayın. Panel açılamıyorsa veya eski sürümdeki bozuk veriler yükseltmeyi engelliyorsa sunucuda ayrıca kurtarma gerekebilir.

### v1.8.38’den geçiş

1. Şifreli panel yedeğinin açıldığını doğrulayın. WireGuard anahtarları ve ayarları için ayrıca VPS yedeğini saklayın.
2. **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Açık panel sekmelerini yenileyin.
3. Ayrı yönetilen VPN sunucuları kullanıyorsanız **VPN sunucuları** ekranında bunları sırayla güncelleyin ve eşitlemeyi kontrol edin. Yalnız WireGuard girişi olarak çalışan VPS’leri yeniden kurmanız gerekmez.
4. Bir test hesabında cihaz sınırını, bağlantıyı kapatıp yeniden açmayı ve VPN üzerinden alan adı çözümlemeyi kontrol edin. Gerekirse **Ayarlar → Panel sürümleri ve geri alma** bölümünde önceki yazılıma dönün.

## Sürüm 1.8.38

### Bağlantı bekliyorsa veya yeni anahtar oluşturulamıyorsa

**Müşteriler → Müşteri ekle** ekranında seçtiğiniz otomatik WireGuard girişinin son kontrol sonucuna bakın. Daha önce doğrulanmış bir girişte dış erişim hatası varsa **Yeniden kontrol et** düğmesini kullanın. Panel yalnız seçtiğiniz girişi sınar. Tünel hazır olduğunda formdaki bilgileri kontrol edip kaydedin. Otomatik yenileme açıksa düzelme açık forma da yansır. Başka bir yönetici atamaları değiştirmişse formu tekrar açıp hedefi doğrulayın.

- **TLS zaman aşımı veya bağlantı kesintisi** durumunda panel aynı giriş IP’sini ve alan adını kullanarak bir kez daha dener. VPN sunucuları ekranındaki tünel ayrıntılarını ve ana sunucunun VPN servis günlüklerini kontrol edin.
- **Sertifika süresi, alan adı veya güven zinciri hatası** devam ettiği sürece yeni atama yapılamaz. Ana VPS’teki sertifika yenileme sonucunu ve girişin DNS kaydını kontrol edin. Ana VPN hizmeti eski, geçersiz bir sertifika sunuyorsa otomatik denetim yerel hatayı, diskteki sertifikayı, özel anahtar eşleşmesini ve yapılandırmayı doğrular. Gerekirse yalnız ana ocserv sürecine yeniden okuma sinyali gönderir. Yeniden kullanıma açmak için dış TLS doğrulamasının da geçmesi gerekir.
- **Ortak giriş IP’si geçici olarak engellendi** uyarısı, VPN hizmetinin engel listesinde ilgili WireGuard adresi görüldüğünde çıkar. Başarısız girişleri inceleyin. Panel engeli kaldırmaz veya cihaz sınırlarını değiştirmez.

Yavaş panel kontrolleri sırasında giriş beklemesini azaltmak için servis kontrolleri müşteri kilidinin dışında çalışır. Periyodik oturum denetimi port içeren IPv4 ve eşlenmiş IPv6 adreslerini de tanır. Tüneller arasında otomatik müşteri taşıma yapılmaz.

**v1.8.37’den geçiş** için şifreli panel yedeğinizi doğrulayın ve WireGuard yapılandırmasını içeren VPS yedeğini saklayın. Ana panelde **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Sayfayı yenileyip sürümü, müşteri sayılarını ve girişleri kontrol edin. Giriş VPS’lerini yeniden kurmanız gerekmez. Bir test hesabıyla bağlantıyı kapatıp tekrar açın. Gerekirse **Ayarlar → Panel sürümleri ve geri alma** bölümündeki önceki yazılım kopyasına dönebilirsiniz.

## Sürüm 1.8.37

### Video takıldığında veya bir site geç açıldığında

1. **Ayarlar → Bu cihazdan hız testi → Hızı ölç** ile sorun yaşadığınız telefonda ölçüm yapın. Aynı ağda ve aynı tarayıcıda VPN açık ve kapalıyken tekrarlayın. Test yaklaşık 2,5 MiB veri aktarır. Yedi küçük HTTPS isteğinin ortanca gecikmesini, ardışık ölçümlerin ortalama mutlak farkını ve iki yönde kısa aktarım hızını gösterir. Panel adresi VPN rotasının dışında kalabilir. Bu test telefon ile panel arasındaki HTTPS yolunu ölçer. Başka bir sitenin video hızını veya UDP kaybını doğrudan ölçmez.
2. **Müşteriler → Şu an çevrimiçi** ekranında bağlı olduğunuz sunucuyu açın. Hesabınızın yanındaki **Ölç → Oturumu test et** düğmesini kullanın. Ana sunucu ve doğrulanmış otomatik WireGuard girişleri desteklenir. Uzak node için yalnız güvenilir oturum bilgisi gösterilir. DTLS ve TLS sayıları toplam oturum sayısı sabitken iki ölçüm arasında değişmişse liste açıkken değişim saati görünür. Aynı hesaptaki bir cihaz çıkıp başka bir cihaz girmiş de olabilir.
3. En fazla iki açık oturumun her birine beş küçük ICMP paketi gönderilir. En az bir yanıt varsa panel ortalama gidiş dönüş süresini ve kısmi kaybı, iki veya daha fazla yanıt varsa gecikmenin standart sapmasını gösterir. Ardından oturumun gerçek IPv4 MTU boyutunda, parçalanmama bayraklı iki paket gönderilir. En az bir büyük yanıt testin geçmesi için yeterlidir. Yanıt gelmemesi cihazın ICMP filtrelemesinden kaynaklanabilir. Tek ölçüme dayanarak MTU değiştirmeyin. Bu kontrol yolun en yüksek MTU değerini aramaz.
4. **Ayarlar → VPN bağlantı teşhisi** bölümünde aynı girişi seçin. Yerel çıkışlı tünellerde DNS süreleri mevcut WhatsApp medya sorgusundan, ana sunucuda example.com sorgusundan alınır. Akıllı DNS’in yalnız VPN içinden ulaşılabilen adresi ölçülemezse panel bunu belirtir. **WireGuard hız testi** giriş VPS’i ve ana sunucu arasındaki hattı sınar. Hedefler TCP için 75 Mbps ve UDP için 35 Mbps’dir.
5. **Hareketler → Bağlantı geçmişi** son 24 saat diliminde manuel oturum ve sunucu kontrollerini saatlik olarak toplar. Aynı oturum yeniden ölçülürse yeniden sayılır. Test yapılmayan saatler ve tarayıcı hız testleri bu toplama girmez. Yalnız toplamlar saklanır. Hesap adları, IP adresleri ve erişim anahtarları bu tabloya yazılmaz. **VPN servis günlükleri** aynı alan adına ait tekrarlanan UDP uyarılarını sayısı ve son UTC zamanıyla gruplar.

### Güvenli yükseltme

Önce şifreli panel yedeğinin açıldığını doğrulayın. WireGuard anahtarları ve yapılandırması için ayrıca VPS yedeğini saklayın. Düşük trafikli bir saatte **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Sayfayı yenileyin. Sürüm numarasını, tünelleri, müşteri sayılarını ve bir deneme hesabıyla bağlantıyı kontrol edin. Bu güncelleme için giriş VPS’lerini yeniden kurmanız gerekmez.

Oturum testi ana sunucuda Ubuntu paketleri `iproute2` ve `iputils-ping` kullanır. Temiz kurulum bunları yükler. Mevcut sunucuda araçlar eksikse ölçüm kullanılamaz. Akıllı DNS açıksa yedek çözümleyiciye daha kısa sürede geçiş, DNS hizmeti bir sonraki kez başladığında devreye girer. Kapalı Akıllı DNS kendiliğinden açılmaz. Güncelleme mevcut DNS sırasını ve MTU değerini bu ölçümlere göre değiştirmez.

Gerekirse **Ayarlar → Panel sürümleri ve geri alma** bölümünde güncelleme öncesi kopyayı seçin. Panel açılamıyorsa ana VPS’te sağlam bir geri dönüş kopyasıyla `sudo /usr/local/sbin/userrtm-panel-recover --recover` komutunu kullanın. Bu komut yazılımı kurtarır. Müşteri kayıtları için ayrıca doğrulanmış yedek gerekir.

## Sürüm 1.8.36

### Hangi müşteri hangi sunucuda?

**Müşteriler** ekranında ilk üç karttan birine dokunarak **Sunucu dağılımı** penceresini açın.

- **Şu an çevrimiçi** oturumların geldiği girişleri gösterir. Bir tüneli, ana sunucuyu veya node’u açarak müşteri adlarını ve her birinin açık oturum sayısını görebilirsiniz. Aynı hesap iki cihazdan bağlandıysa toplamda bir müşteri ve iki oturum görünür. İki farklı sunucudaki aynı hesap genel müşteri toplamında bir kez sayılır.
- **Aktif kullanıcılar** süresi dolmamış, açık hesapları atandıkları tünele göre gruplar. **Toplam anahtar** profil bağlantısı olan hesapları gösterir. Tünel seçilmeyen hesaplar ayrı görünür. Bu iki sekme müşteri atamalarını değiştirmez.
- **VPN sunucuları** ekranındaki tünel kartında **Çevrimiçi** sayısına dokununca o girişin listesi en üstte açılır. Müşteri adı veya sunucuyla arama yapın. Liste aynı otomatik yenileme ayarını kullanır. Yenile simgesiyle istediğiniz an güncelleyebilirsiniz.

Veri alınamayan sunucuda **—** görünür. **≥** yalnızca doğrulanabilen en düşük toplamı belirtir. Girişi belirlenemeyen oturumlar ayrıca gösterilir. Müşterinin atandığı tünel, bağlantının nereden geldiğini tahmin etmek için kullanılmaz.

### WireGuard bağlıyken görünen uyarılar

WireGuard durumu ile girişin dışarıdan DNS, TCP 443 ve TLS kontrolleri ayrı görünür. Daha önce doğrulanmış bir girişin ilk geçici kontrol hatasında **Tekrar kontrol ediliyor** uyarısı çıkar. Tekrarlayan hata kırmızı görünür. Yeni atamalar doğrulama başarılı olana kadar bekler. Mevcut müşterileri silmeyin veya tüneli yeniden kurmayın. **Tünel ayarları → Yenile** ile hangi kontrolün başarısız olduğuna bakın. WireGuard bağlantısı tek başına yeni bir VPN bağlantısının kurulabildiğini kanıtlamaz.

**v1.8.35’ten güncelleme** öncesi şifreli panel yedeğinin açıldığını doğrulayın. Panel yedeği dışında kalan WireGuard yapılandırması ve anahtarları için ayrıca VPS yedeğini saklayın. Düşük trafikli bir zamanda **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Sayfayı yenileyip kurulu sürümü, girişleri ve müşteri sayılarını kontrol edin. Bu özellikler için mevcut giriş VPS’lerini yeniden kurmanız gerekmez.

## Sürüm 1.8.35

**v1.8.34’ten geçiş** için önce şifreli panel yedeğinin açıldığını doğrulayın. WireGuard anahtarlarını da içeren ayrı bir VPS yedeğini koruyun. Panel yedeği `/etc/wireguard` dizinini içermez. Düşük trafikli bir zamanda **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Sayfayı yenileyip kurulu sürümü, ilk girişin domainini ve atanan müşteri sayısını kontrol edin. v1.8.34’te çalışan ilk girişin kurulumunu tekrarlamanız gerekmez.

### İkinci WireGuard girişini ekleme

1. **Ayrı bir giriş VPS’i** ve yeni bir domain hazırlayın. Domainin A kaydını doğrudan bu VPS’in genel IPv4 adresine yönlendirin. Bu IPv4 kurulumunda giriş için AAAA kaydı kullanmayın. Girişte TCP 80, TCP 443 ve UDP 443 tünele ayrılır. Ana sunucunun WireGuard çıkışı için UDP 51821 erişilebilir olmalıdır.
2. **VPN sunucuları → + Yeni tünel ekle** düğmesine basın. **Ana panele otomatik tünel** seçeneğinde yeni domaini ve yeni VPS’in genel IPv4 adresini yazıp **Giriş VPS’ini kaydet** düğmesine basın. Aynı domaini veya kayıtlı giriş IP’sini ikinci kez kullanamazsınız. Formdan **Vazgeç** ile çıkmak kayıt oluşturmaz.
3. Gösterilen kayıt anahtarını güvenle saklayın. **Giriş kurulum komutunu kopyala** ile aldığınız komutu yalnızca **yeni giriş VPS’inde** çalıştırın. Terminal istediğinde yeni kaydın anahtarını girin. Anahtarı komuta veya bir destek mesajına eklemeyin. Gerekirse yeni domainin kartındaki **Tünel ayarları → Kayıt anahtarı** yolunu kullanın.
4. **Yenile** ile WireGuard bağlantısını, dış erişimi ve TLS sonucunu kontrol edin. **Müşteri ata** etkinleşince bu girişten yararlanacak hesapları seçin. Onaylayana kadar yeni giriş, tünel atanmamış hesaplara açık olabilir. Önce boş bir listeyle onaylayarak erişimi kapatabilirsiniz. İlk tünele atanmış müşteriler ikinci girişe kendiliğinden taşınmaz.
5. Daha sonra **hedef** kartta **Müşteri taşı → Şu anki tünel** ile kaynak domaini seçin. İsimleri işaretleyin veya filtreleyip **Görünenleri seç** düğmesine basın. **Taşınacaklar** listesini kontrol edip onaylayın. Örneğin 15 hesaptan 5’ini seçerseniz ilk girişte 10 kişi kalır. Tünel başına kişi sınırı yoktur. Taşınan hesapların eski bağlantıları kesilebilir. Müşteri kendi kurulum bağlantısını yeniden açmalı, kayıtlı XML kullanıyorsa yeni profili içe aktarmalıdır.
6. Yeni hesap için **Müşteri ekle → Müşteri tüneli** alanından giriş seçin. İsterseniz karttaki **Yeni müşteriler için varsayılan yap** seçeneğini kullanın. **Genel VPN erişimi** yalnız tünel atanmamış müşterilerin ortak bağlantısını yönetir. Özel girişleri burada seçmeniz gerekmez.

### Karttaki sayılar

**Atanan** sayısı çevrimdışı veya durdurulmuş hesapları da içerir. **Çevrimiçi** aynı girişe bağlı farklı kullanıcı adlarını, **Oturum** açık bağlantıları sayar. İki cihazıyla bağlanan tek kişi iki oturum açabilir. **WireGuard sayaçları** giriş VPS’inin aldığı ve gönderdiği veriyi gösterir. Yeniden başlatma bu sayaçları sıfırlayabilir. Ölçüm alınamadığında panel çizgi gösterir. **İletişim yok** uyarısında girişin son durumunu **Tünel ayarları** bölümünden kontrol edin.

### Güncellemeden geri dönüş

Panel açılıyorsa kayıtlı çalışan sürümü geri yükleyin. Panel açılmıyor ve ana sunucuda güncelleme öncesi sağlam bir geri dönüş kopyası varsa SSH üzerinden şu komutu çalıştırın.

```bash
sudo /usr/local/sbin/userrtm-panel-recover --recover
```

Ardından HTTPS panelini ve kurulu sürümü kontrol edin. Bir deneme hesabıyla kişisel bağlantıdan giriş yapın. Bu komut panelin yazılım kopyasını kurtarır. Müşteri taşımalarını geri almak için önceki tünelin kartından ilgili hesapları geri taşıyın.

## Sürüm 1.8.34

**Yükseltme öncesinde** şifreli yedek alın ve geri yüklenebildiğini doğrulayın. v1.8.31, v1.8.32 ve v1.8.33 sürümlerinden **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yoluyla yükseltebilirsiniz. v1.8.30 için ana panel sunucusunda [sürüme sabitlenmiş kurulum komutunu](#tek-komutla-kurulum) kullanın. Paneli yenileyip kurulu sürümün v1.8.34 olduğunu kontrol edin.

### Tünel müşterileri

Her **otomatik WireGuard girişine** hangi müşterilerin bağlanacağını seçebilirsiniz. Tünel başına kişi sınırı yoktur. Karttaki sayı, çevrimdışı, durdurulmuş ve süresi dolmuş hesaplar dahil tüm atanmış müşterileri gösterir. Hesap başına eşzamanlı cihaz sınırı ayrı çalışır. Manuel giriş ve bağımsız VPN node'ları bu listede yer almaz.

### İlk grupları oluşturma

1. Güncelleme mevcut hesapları kendiliğinden taşımaz. Daha önce hesap eşitlemiş eski VPN node’larını **VPN sunucuları → Node’u güncelle** ile güncelleyin ve merkeze bağlanmalarını bekleyin.
2. **VPN sunucuları → Tünel müşterileri** bölümünde ilk girişte **Müşteri ata** seçin. Bu girişte kalacak mevcut hesapların tamamını işaretleyin. Onaydan sonra seçilmeyen hesaplar bu girişten tekrar bağlanamaz. Hâlihazırda doğru girişte olan atanmış müşterilerin oturumları korunur.
3. İkinci otomatik geçidin domaini ve bağlantısı doğrulanınca aynı bölümde **Müşteri ata** ile yönetimi açın. Boş bir grupla başlayabilirsiniz. **Yeni müşteriler için varsayılan yap** isteğe bağlıdır. Varsayılanı değiştirmek önceki müşterileri taşımaz.
4. **Müşteri ekle → Müşteri tüneli** alanında domain ve sayıya bakarak seçim yapın. Tünel atadığınız kişiye kendi kurulum bağlantısını veya QR kodunu verin. Genel erişim, yönetilen girişleri kapsamaz.

### Seçili müşterileri taşıma

Hedef girişin **Yönet** (v1.8.35 ile **Müşteri taşı**) düğmesini açın. **Şu anki tünel** filtresinden kaynak girişi seçin. Arama yapıp isimleri işaretleyin veya **Görünenleri seç** düğmesini kullanın. **Taşınacaklar** bölümündeki isimleri ve toplamı kontrol edip onaylayın. Hedefin mevcut üyeleri korunur. Başka bir yönetici listeyi değiştirirse listeyi yenileyip yeniden seçin.

Her atanmış hesabın tek bir girişi vardır. Taşımada kişisel bağlantı, parola, cihaz sınırı, süre ve geçmiş korunur. Panel eski girişteki seçili oturumların kapatılmasını ister ve sonucu kontrol eder. Kapanış doğrulanamazsa uyarı gösterir. Uzak node’lardaki açık oturumlar eşitleme sırasında kapanır. Telefonda kayıtlı eski profil kendiliğinden güncellenmeyebilir. Aynı kişisel bağlantıdan profili tekrar içe aktarıp yeniden bağlanın. Domain değişince onaylanmış yeni adres aynı müşteri grubuna uygulanır.

Atanan giriş kaybolursa başka bir sunucu otomatik açılmaz. Yeni giriş için hesabı taşıyın. Genel erişime döndürmek için müşteri menüsündeki **Müşteri tüneli** seçeneğini kullanın. Bir tüneli kaldırmadan önce üyelerini taşıyıp yönetimi kapatın.

**Geri dönüş** için tünel atamasını destekleyen bir sürüm yedeği seçin. Güncel kurtarma aracı, atama varken bu kuralları tanımayan sürüme dönüşü engeller. Eski kurtarma betiğini elle çalıştırmak bu korumayı devre dışı bırakabilir. Daha eski bir sürüme dönmeniz gerekiyorsa erişimin genişleyeceğini dikkate alın ve önce tüm atamaları ve tünel kısıtlamalarını panelden kaldırın.

## Sürüm 1.8.33

**Yükseltmeden önce** sunucu yedeğinizin geri yüklenebilir olduğunu doğrulayın.

1. v1.8.31 veya v1.8.32 kullanıyorsanız **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. v1.8.30 kullanıyorsanız ilk yükseltmeyi ana panel sunucusunda [sürüme sabitlenmiş kurulum komutuyla](#tek-komutla-kurulum) yapın.
2. Açık panel sekmelerini yenileyip kurulu sürümün v1.8.33 olduğunu kontrol edin.
3. Yönetilen VPN node’larında da yeni model alanlarını okumak için **VPN sunucuları** bölümünde ilgili karttan **Node’u güncelle** seçeneğini kullanın. Her node’un sürümünü aynı karttan kontrol edin.

### OpenConnect telefon modeli

Öncelik VPN oturumunun bildirdiği modeldedir. Android OpenConnect model göndermiyorsa müşterinin kendi telefonunda **kişisel kurulum bağlantısını** Chrome ile açıp **OpenConnect** seçin. Tarayıcı model paylaşırsa müşteri listesini yenileyin. Tek oturumda model, örneğin **Kurulum · SM-S948B** şeklinde görünür. Bu etiket kurulum sayfasını açan telefonu belirtir. Kurulum bağlantısını yönetici telefonunda açmayın.

Ortak kurulum bağlantısı hiçbir müşteri adına model kaydetmez. Birden fazla oturumda tarayıcı bilgisi cihaz ayrıntılarında ayrı gösterilir. İstemci ve tarayıcı model paylaşmazsa panel model tahmin etmez.

## Sürüm 1.8.32

v1.8.32’de node ve gateway yazılımı v1.8.31 ile aynıdır.

Müşteri menüsündeki **Sil** seçeneği tek onayla yalnızca seçilen hesabı kaldırır. Aynı kullanıcı adına ait yinelenen parola satırları, kişisel bağlantılar, cihaz sınırı, cihaz geçmişi ve trafik kayıtları temizlenir. Yönetici işlem geçmişi ve daha önce alınmış yedekler korunur. Hesabı geçici olarak kapatmak için **Hesap durumu** anahtarını kullanın.

Eski VPN oturumları kapanınca aynı kullanıcı adıyla yeni bir hesap oluşturabilirsiniz. Yeni kişisel bağlantıyı müşteriye iletin. Çevrimdışı node’lar güncel kayıtları ilk eşitlemede alır. Eski bir silme onayı aynı adla yeniden oluşturulmuş hesaba uygulanmaz.

Telegram yedek parolası 8–256 karakter olabilir. Özel karakter zorunlu değildir. Başta ve sonda boşluk bırakmayın. 8–15 karakterlik bir parola kaydederken panel onay ister. Yedeği ele geçiren biri kısa parolaları daha kolay tahmin edebilir. En az 16 karakterli, benzersiz bir parola önerilir.

Parolayı değiştirdiğinizde eski yedekler kendi parolalarıyla açılır. Kısa parolalı bir yedeği başka bir sunucuda parolayla açmak için v1.8.32 veya üstünü kullanın. v1.8.31 elle girilen parolalarda en az 16 karakter ister.

## Sürüm 1.8.31

Bu sürüm v1.8.30 tabanında #42 ve #38 değişikliklerini bir araya getirir. [İlk yükseltme, geri dönüş ve saha testleri](RELEASE-1.8.31.md) için sürüm notlarına bakın. Mevcut v1.8.30 panelindeki güncelleme düğmesi eski güncelleyiciyi çalıştırır. İlk yükseltmeyi yeni kurucu ile yapın.

- OpenConnect yedek adresleri, DNS teşhisi ve yeniden bağlanma ayarları korunur. Ortak XML profilinde ilk giriş **UserrTM Servers** olarak gösterilir. Kişisel Cisco profilinde her adresin kendi kısa sunucu kodu vardır. OpenConnect dosyasında adresler adlarıyla listelenir.
- Oturum bilgisi, kurulum tarayıcısı ve geçmiş kayıtlar ayrı gösterilir. Aynı modelde eşzamanlı oturumlar ayrı sayılır. Telefonun paylaşmadığı model tahmin edilmez.
- Müşteri silinince ve aynı ad yeniden kullanıldığında eski trafik ile cihaz kayıtları yeni hesaba aktarılmaz.
- Telegram’a yalnızca şifreli `.ugbackup` dosyası gönderilir. Önce ayrı bir yedek parolası kaydedin. Otomatik gönderim kapalıyken elle yedek gönderilebilir. Zamanlayıcı 5, 10 veya 24 saatte bir gönderim sunar. ZIP içeriği, JSON, SQLite ve eski WAL kayıtları yükleme öncesi doğrulanır.
- Geri yüklemede paneldeki son doğrulanmış node toplamları başlangıç değeri olur. Güncel node yazılımı eski oturumları kapatır ve yeni sayaçları ayrı tutar. Eski node’lar güncellenene kadar ilgili trafik raporları sınırlanır.
- Otomatik WireGuard girişinde alan adı değiştirilebilir. Yeni adres aynı gateway IP’sine yönelmeli ve TLS kontrolünü geçmelidir. Bekleyen değişiklik iptal edilebilir.
- Türkçe, Türkmençe, Rusça ve İngilizce menüler, aydınlık ve koyu görünüm, sabit müşteri araması, yenileme, QR ve paylaşım kontrolleri güncellendi.

- [Şifreli yedek, ortak oturum sınırı, yükseltme ve çevrimdışı geri dönüş kılavuzu](RELEASE-1.8.31.md)

## Sürüm 1.8.30

- OpenConnect telefonda yeniden bağlanırken günlükte `127.0.0.1:443` görünüyorsa, aynı kişisel kurulum linkini açıp **OpenConnect** seç. Panelde yayımlanan yedek adreslerden birine dokun ve uygulamada o sunucuyu seç. Mevcut hesabını kullanabilirsin.
- Yedek adres eklemek için **Ayarlar → Sabit abonelik ve VPN sunucuları → Yedek VPN domain/IP** alanına, müşteri hesabını kabul eden ve geçerli TLS sertifikası bulunan diğer VPN girişini kaydet. Çalıştığını VPN kapalıyken müşterinin ağından doğrula.
- **VPN bağlantı teşhisi**, panelin sorguladığı alan adı yalnızca geri döngü veya özel ağ adresleri döndürdüğünde DNS kontrolünü başarısız gösterir. Telefon farklı bir DNS yanıtı alabilir.

## 1.8.29 dalındaki değişiklikler (1.8.31’e dahil edildi)

- Dördüncü bağımsız inceleme sonrası: node kayıtları ve node kullanım dosyaları geri yüklenen arşive göre değiştirilir; arşivde bulunmayan eski node kayıtları ve kullanım dosyaları temizlenir. Kayıtlı olmayan node kullanım verileri geri yüklenmez; geri alma eski dosyaları korur.
- Parolası bulunmayan süresi dolmuş/durdurulmuş müşterilerin etkisiz cihaz ayarları yedeklemeyi engellemez. Parola kaydı bulunan müşterilerin mevcut cihaz ayar dosyalarında tek ve doğru max-same-clients değeri zorunludur; boş, yorumdan ibaret veya yinelenen limit dosyaları reddedilir.
- 1.8.29 dalında uzak node’ların eski sayaçları tekrar gönderebildiği doğrulandı. 1.8.31’de geri yükleme sonrası eski raporlar reddedilir.

- Üçüncü bağımsız inceleme sonrası: yedek oluşturma, yükleme ve geri yükleme aşamalarında zorunlu müşteri verileri, JSON kayıtları, parola/cihaz limiti tutarlılığı ve SQLite bütünlüğü doğrulanır. Bozuk veya eksik müşteri verisi olan arşivler reddedilir.
- Müşterisiz eski yedeklerde eksik metadata boş liste olarak uygulanır; eski müşteri limitleri ve arşivde bulunmayan trafik veritabanı geri yükleme işleminde temizlenir. Başarısız geri yüklemede bu dosyalar da emniyet yedeğinden geri alınır.
- Otomatik geri alma sonrasında panelin HTTPS sağlık kontrolü tekrar yapılır. Emniyet yedeği oluşturulamayan bozuk sistemlerde otomatik geri yükleme güvenlik nedeniyle durdurulur.

- İkinci bağımsız inceleme sonrası: emniyet yedeği panel ve VPN durdurulduktan ve müşteri işlem kilidi alındıktan sonra oluşturulur. Eşzamanlı geri yükleme engellenir; önceki servis durumları korunur ve açık panel için yerel HTTPS sağlık kontrolü yapılır.
- Okunamayan yedek dosyaları artık sessizce atlanmaz. Zorunlu yapılandırma, parola, gizli anahtar ve panel veritabanı dosyaları doğrulanır; müşteri varsa metadata zorunludur. SQLite panel ve trafik veritabanları tutarlı kopyalanır.
- Oturum iptal sırası periyodik kontroller arasında saklanır; sürekli zaman aşımına uğrayan hesaplar diğer hesapları aç bırakmaz.

- Bağımsız inceleme sonrası: geri yükleme servis başlangıcını doğrular, başarısızlıkta önceki dosyaları ve servis durumunu geri almayı dener; yedek oluşturma aynı boyut ve bütünlük sınırlarını uygular. Büyük yedekler sessizce gönderilmez.
- Eksik parola kaydı bulunan süresi dolmuş hesaplar diğer hesapları engellemez; silinen hesapların oturum iptali doğrulanana kadar bekleme kaydı tutulur.
- Telegram gönderimi sırasında yapılan ayar değişiklikleri korunur. Aynı modeldeki canlı oturumlar ayrı raporlanır; bu fiziksel cihaz kimliği doğrulaması değildir.

- Otomatik Telegram yedeklemesi kapalıyken manuel gönderim çalışır; zaman aralığı yalnızca otomatik gönderimde değerlendirilir.
- Yedek arşivinde bulunan `/etc/sysctl.d/90-userrtm-speed.conf` dosyası geri yükleme doğrulamasında kabul edilir; diğer sistem dosyalarına izin verilmez.
- Süresi dolan, durdurulan ve silinen hesapların ana sunucudaki açık oturumları kullanıcı bazında kapatılır. Süre kontrolü, durdurulmuş/süresi dolmuş hesaplar için başarısız kapatma işlemlerini yeniden dener. Node tarafındaki mevcut iptal mekanizması korunur.
- Canlı cihaz telemetrisi ana sunucu ve node birleşiminde 10 cihaza kadar raporlanır. Node'ları da güncelleyin. v1.8.31 ile yönetilen ana sunucu ve güncel node’lar yeni girişlerde ortak oturum sınırını uygular. Bir oturumun hangi fiziksel telefona ait olduğu her zaman doğrulanamaz.
- Müşteri listesi eşitlemesi hesap işlemleriyle aynı dosya kilidini kullanır.

## Sürüm 1.8.28

- Süresi dolan müşteriler için satır, kullanıcı adı ve bağlantı noktası normal renklerine döndürüldü. Bağlantı sütununda yalnızca küçük sarı saat simgesi gösterilir; ayrıntılı hesap durumu ve süre filtresi korunur. Cihaz sınırı 1–10 olarak kalır.

## Sürüm 1.8.27

- Süresi dolan müşteriler kapalı satırda sarı renk ve “Süresi doldu” etiketiyle görünür; müşteri filtresinden ayrıca seçilebilir. Durdurulan hesapların kırmızı görünümü korunur.
- Yeni müşteri ve mevcut müşteri cihaz sınırı 1–10 eşzamanlı oturum olarak genişletildi; varsayılan 1 olarak kaldı. API ve node doğrulamaları da güncellendi. 4 üzeri bir limit atamadan önce bağlı VPN node'larını bu sürüme güncelleyin. Limit her node üzerinde ayrı uygulanır.

## Sürüm 1.8.26

- Yönetici girişi aynı tarayıcı ve panel adresinde 30 gün hatırlanır. Süre ilk girişte başlar. Paneli başka bir sayfadaki bağlantıdan açınca da geçerli oturum kullanılır.
- Ayarlar sayfasındaki yinelenen alt başlık kaldırıldı.

## Sürüm 1.8.25

- Ayarlar → VPN bağlantı teşhisi bölümünde otomatik WireGuard girişini seçip **Gateway trafiğini ölç** düğmesine bas. Ölçüm sırasında bu girişten VPN kullan. Panel iki gateway raporunu karşılaştırır, TCP ve UDP için iki yöndeki bayt farkını ve son WireGuard el sıkışma zamanını gösterir. Eksik veya geriye giden sayaçlar bilinmiyor olarak görünür.
- Müşteriler sayfasında bugün veya bugünü içeren 3 ve 7 takvim günü içinde bitecek abonelikleri filtreleyebilirsin. En erken bitecek müşteri üstte görünür. Müşteri satırını açıp **+30 gün uzat** düğmesiyle kalan süreyi koruyabilirsin.
- Kurulum betiği seçilen role göre DNS çözümlemesini ve gerekli yerel portları paket kurulumundan önce kontrol eder. Yeni node için DNS ve isteğe bağlı sertifika portu uyarı olarak gösterilir. Gateway kurulumunda doğrudan panel IP seçimi desteklenir.

## Sürüm 1.8.24

- VPN sunucuları sayfasındaki yinelenen başlık kaldırıldı. Yenileme düğmesi sağda, erişilebilir etiketli ve yükleme sırasında dönen kompakt bir simge olarak gösterilir. Node ve tünel işlemleri değişmedi.

## Sürüm 1.8.23

- Müşteri listesinde 10/25/50/100 kayıtlık sayfalama; önceki/sonraki, numaralı sayfalar ve toplam kayıt sayısı. Sayfa boyutu tarayıcıda saklanır.
- Arama ve bağlantı filtresi tüm müşterilerde çalışır, otomatik yenileme geçerli sayfayı korur.
- Ortak kurulum bağlantısı başlık yanındaki küçük bağlantı simgesinden kopyalanır.
- Müşteri araç çubuğu ve tablo başlıkları kaydırma sırasında üstte kalır. Müşteri ekleme formu açıldığında normal kaydırma kullanılır.

## Sürüm 1.8.22

- Müşteri detayındaki işlem simgeleri sağa hizalandı; dar ekranlarda satır kaydırma sağ hizayı korur.
- Üç nokta menüsü sağdaki düğmenin kenarına hizalanır, ekran ve kart sınırına göre sola genişler; yukarı/aşağı açılma korunur.

## Sürüm 1.8.21

- Müşteri menüsü kart ve ekran sınırlarına göre konumlanır; küçük ekranlarda kaydırılabilir.
- Telefon simgesi bildirilen cihazları ve cihaz geçmişini açar; büyük cihaz kutusu kaldırıldı. Hesap etkinleştirme/durdurma üç nokta menüsündeki anahtara taşındı.
- Yönetici oturumu başarılı girişten itibaren 7 gün geçerlidir; otomatik istekler süreyi uzatmaz. Eski oturumlar bir kez yeniden giriş gerektirir. Güvenli cookie ve CSRF koruması korunur.
- Ocserv 1.4.1 ve üstünde vhost UDP port tekrarları temizlenir. Eski sürümlerde DTLS uyumluluğu için gerekli tanımlar korunur; tekrarlayan günlük satırları sayıyla gösterilir.

## Sürüm 1.8.20

- Müşteri pencerelerinde dış alana dokunarak güvenli kapatma; kaydetme işlemi sırasında kapanmaz.
- Yenileme menüsü: manuel, 5/15/30/60 saniye; seçim tarayıcıda saklanır. Yenileme simgesi azaltılmış hareket ayarında da dönmeye çalışır, diğer animasyonlar sistem tercihine uyar.
- Kişisel kurulum QR kodu tarayıcıda oluşturulur; PNG kaydetme, kopyalama ve desteklenen telefonlarda paylaşım. Üçüncü taraf QR isteği yoktur. MIT lisanslı Kazuhiko Arase QR Code Generator kaynak kodu dahil edilmiştir.
- Son 30 bildirilen cihaz/istemci türü, ilk/son görülme zamanı ile trafik veritabanında saklanır; ana sunucu ve güncel yönetilen node kayıtları birleştirilir. Eski son cihaz bilgisi korunur; geçmişte saklanmayan cihazlar geri getirilemez. Aynı bildirilen bilgiler fiziksel cihaz kimliği değildir.

## Sürüm 1.8.19

- Müşteri yenileme simgesi açık CSS seçicileri ve en az 750 ms geri bildirim kullanır; azaltılmış hareket tercihinde sabit renkli durum gösterir.
- Durdurulan hesaplar kırmızı satır ve yerelleştirilmiş durum etiketiyle görünür; etkinleştirmede normal görünüm geri gelir. Oturum kapatma panel menüsünden kaldırıldı, diğer işlemler sol hizalandı.
- Son hareketler ve geri dönüş sürümleri üç kayıtla başlar; diğer kayıtlar açılır bölümde korunur. Akıllı DNS ve Telegram yedekleme alanları katlanabilir.
- VPN sunucusu, müşteri veritabanı ve mevcut API davranışları değiştirilmedi.

## Sürüm 1.8.18

- Mobil müşteri işlem menüsü kartın sağ kenarında açılır.
- Yönetim paneli, giriş ekranı ve ana ekran kısayolu UserrTM logosunu kullanır.
- Müşteri listesindeki yenile simgesi ilk yüklemede, elle yenilemede ve panel güncellemesi sırasında döner.
- Bayi API’si kurulumun oluşturduğu token dosyasını okur. Cisco kurulum ekranı platform bilinmediğinde iki mağazayı da gösterir. Sertifika yenileme geçişi, panelin oluşturduğu iki betik biçimini tanır ve etkin Nginx servisini yeniden yükler.

## Sürüm 1.8.16

- Müşteri listesi OpenConnect için kişisel kurulum sayfasından alınmış Android modelini çevrimiçi ve çevrimdışı durumda gösterir. Panel modelin kaynağını belirtir. Birden çok oturumda tarayıcıdan alınan bilgi müşteri hesabı altında bir kez gösterilir.
- Android tarayıcısı OpenConnect kurulum sayfasını açarken model kodunu gönderirse panel aynı istekte kaydeder.

## Sürüm 1.8.11

- Müşteri listesi 10 saniyede bir hafif API ile eşitlenir; tam panel durumu ve günlükler her yenilemede yeniden yüklenmez.
- Müşteri satırındaki sık işlemler simge düğmelerine alındı; cihaz sınırı, oturum kapatma, parola ve silme işlemleri erişilebilir bir ⋮ menüsünde toplandı.
- Kurulum sayfası uygulama simgelerini yerel görsel dosyalarından yükler ve UserrTM marka logosu gösterir.
- OpenConnect için uygulamanın belgelenmiş `openconnect://` bağlantı akışı korunur. Üçüncü taraf istemcinin profil adını veya uygulama içindeki profil simgesini bu bağlantıyla dışarıdan belirleme desteği yayımlanmış belgelerde yer almıyor.

## Sürüm 1.8.12

- Panel güncellemesi OpenConnect, Cisco ve UserrTM görsellerini yönetilen dosya listesine ekler; eski güncelleme yardımcısı ilk geçişte bu dosyaları taşıyamamıştı.
- Müşteri ⋮ menüsü için ilk mobil konumlandırma eklendi; animasyonlu kartın sabit konumu sınırlaması v1.8.13'te giderildi.
- OpenConnect Java istemcisi Android olarak tanımlanır; aynı istemci bilgisinin yinelenen satırları cihaz listesinde tekilleştirilir. İstemci model göndermediğinde gerçek telefon modeli gösterilemez.

## Sürüm 1.8.13

- 1.8.12'de yeni logo dosyaları, o sırada kurulu eski güncelleme yardımcısının dosya listesinde bulunmadığından ilk güncellemede sunucuya aktarılamadı. Güncelleyici dosya listesi ve paket doğrulaması yenilendi; bu sürüm logoları sunucuya taşır.
- Müşteri ⋮ menüsü sabit koordinatla değil, kendi düğmesine göre açılır. Böylece açılır kart animasyonları menüyü ekran dışına taşımaz.
- OpenConnect müşterisi kişisel kurulum sayfasını Chrome'da açtığında, tarayıcı destekliyorsa telefon modeli açıklama gösterildikten sonra güvenli cihaz ipucu üzerinden kaydedilir. Bu bilgi sadece OpenConnect Android oturumunda, istemci model bildirmediğinde yedek olarak gösterilir.

## Sürüm 1.8.14

- Kurulum ekranındaki OpenConnect, Cisco ve UserrTM logoları sayfanın içine veri olarak gömülür. Logo gösterimi için `/static` dosya isteğine veya ayrı dosya kopyalama adımına bağlı değildir.

## Sürüm 1.8.15

- OpenConnect kurulum sayfası telefon modelini tarayıcıdan bildirir; uygulamaya geçişten önce bildirimi güvenilir biçimde kuyruğa alır.
- Android tarayıcısının User-Agent Client Hints desteği varsa model bilgisi `Sec-CH-UA-Model` başlığından da alınır. Tarayıcı model bilgisini gizlerse panel yalnızca Android/iOS bilgisini gösterebilir.

## Sürüm 1.8.8

- Müşteri kurulum linki önce Cisco Secure Client veya OpenConnect seçtirir; seçilen uygulamaya göre bağlantı ekranı açılır.
- OpenConnect için güncel VPN sunucu adresini içeren profil bağlantısı eklenir. Panelde domain değiştiğinde aynı kişisel link yeni adresi kullanır; uygulamadaki eski profil korunur.
- Kurulum sayfası Türkçe, Türkmençe, Rusça ve İngilizceyi tarayıcı dilinden seçer; açık/koyu görünümü telefonun renk tercihine uyar.

## Sürüm 1.8.7

- VPN hız ayarları panelden elle uygulanmaz; yeni ana panel kurulumunda standart TCP/UDP 443, MTU 1320, TCP MSS clamping ve UDP NAT kuralları yapılandırılır. MTU keşfi kapalı ve sıkıştırma devre dışı tutulur. FQ etkinleştirilir, BBR yalnızca VPS çekirdeği destekliyorsa uygulanır; desteklenmeyen sistemde kurulum devam eder.
- Ayarlar bölümündeki hız optimizasyonu düğmesi kaldırıldı. Bu değişiklik WhatsApp ses yüklemesinin her ağda kesin çözüleceği garantisini vermez.

## Sürüm 1.8.6

- Hız optimizasyonu ve ağ onarımı VPN istemcilerinin UDP iletim/NAT kurallarını ayrı kontrol eder; aktif UFW’de VPN UDP portuna izin verir. Sağlayıcı güvenlik duvarı ayrıca kontrol edilmelidir. Değişiklik WhatsApp’a özel değildir ve müşteri verilerini değiştirmez.

## Sürüm 1.8.5

- Yeni kurulum ve panel güncellemesi `tcp_bbr` modülünü isteğe bağlı olarak yüklemeyi dener; çekirdek destekliyorsa yeniden başlatma için kalıcı modül kaydı ekler. Destek yoksa kurulum BBR olmadan devam eder. Hız düğmesi de BBR’yi yeniden dener.

## Sürüm 1.8.4

- VPN hız optimizasyonu, `sysctl.d` ayar dosyasını panelin salt okunur dosya alanından değil, root yetkili sistem güncelleme servisi üzerinden yazar ve uygular. Başarısız olursa önceki sysctl ve VPN yapılandırmasını geri yükler.

## Sürüm 1.8.3

- Hız optimizasyonunun `sysctl.d` ayar dosyasını yazabilmesi için panel servisinin salt okunur dosya sistemi kuralına gerekli, dar kapsamlı yazma izni eklendi.

## Sürüm 1.8.2

- BBR desteklemeyen çekirdeklerde hız optimizasyonu artık tümden iptal olmaz; UDP/DTLS, MTU, MSS ve FQ uygulanır, BBR destek durumu panelde açıkça gösterilir.
- Telegram yedekleme zamanlayıcısı eksikse ayar kaydında panel güncelleme yardımcısıyla onarılır. Seçilen yedekleme aralığı zamanlayıcıyı etkinleştirir; "Kapalı" seçimi durdurur.

## Sürüm 1.8.1

Telegram yedekleme zamanlayıcısı ve DNS yönlendirici servis birimleri panel güncellemesi sırasında kurulur. Panel işlemi artık salt okunur systemd dizinine birim yazmaya çalışmaz; zamanlayıcı seçilen aralığı saatlik kontrol ederek uygular.

## Sürüm 1.8.0

- Hız ayarı tek işlemde UDP/DTLS 443, MTU 1320, TCP MSS clamping, BBR/FQ ve modern GnuTLS şifre önceliğini uygular; `ocserv -t` doğrulaması başarısız olursa VPN yapılandırması geri alınır.
- Alan adı kuralları IP DNS veya HTTPS DoH upstream kullanabilir. VPN DNS sorguları yalnızca VPN arayüzünden iç DNS yönlendiricisine aktarılır; genel sorgular varsayılan upstream’lere gider.
  Örnek: `[{"domains":["youtube.com","googlevideo.com","ytimg.com","youtu.be"],"upstream":"https://dns.google/dns-query"}]`. Ayarlar bölümündeki JSON alanına alan adı/IP veya HTTPS DoH URL’si girilir.
- Önceki sürümlerin ZIP yedekleri geri yüklenebilir. v1.8.31, Telegram’a yalnız şifreli arşiv gönderir. Arşiv müşteri parolaları ve özel anahtarlar içerir; Telegram botunun hedef sohbetini özel ve güvenli tut. Bot tokenı yedek ZIP’e yazılmaz; yeni sunucuya taşırken tokenı yeniden ayarla.
- Güncelleme öncesi otomatik kod/yapılandırma anlık görüntüleri panelde listelenir ve geri alınabilir. Sürüm geri alma müşteri veritabanına dokunmaz; ayrı ZIP geri yükleme işlemi müşteri verilerini geri yükler.

## Sürüm 1.7.29

Yükseltici, eski ve yeni AdGuard temizleme işlev adlarını uyumlu biçimde tanır. Güncelleme bu adımda `KeyError` ile yarıda kesilmez; eski AdGuard servisini kaldırma geçişi korunur.

## Sürüm 1.7.28

Önceki AdGuard temizleme adımıyla uyumluluk düzeltildi.

## Sürüm 1.7.27

- AnyConnect ayarlarından AdGuard bölümü, AdGuard DNS seçeneği ve kurulum adımı kaldırıldı.
- Bu sürüme güncellerken eski AdGuard servisi, web yönlendirmesi ve `10.254.53.1` DNS kaydı temizlenir. Başka DNS adresleri korunur; tek kayıt AdGuard adresiyse `1.1.1.1` ve `1.0.0.1` kullanılır.

## Sürüm 1.7.26

JavaScript’in dil sözlüğü başlangıç hatası giderildi; panel verileri tekrar yüklenir.

## Sürüm 1.7.23

- Güncelleme, panelin daha önce eklediği Türkmenistan ve yerel IPv4 rota bloğunu ve ilgili kurulum profil seçeneğini kaldırır.

## Sürüm 1.7.22

- Eski giriş formu gönderilirse panel güncel giriş formunu açar. Süresi geçmiş panel istekleri sayfayı yeniler ve işlemi tekrar göndermek kullanıcıya kalır.
- Giriş ve yönetim sayfaları tarayıcı ve ara sunucu önbelleğine alınmaz.

## Tek komutla kurulum

Önce [v1.8.107 yayınının](https://github.com/userrtm/userrtm-anyconnect-panel/releases/tag/v1.8.107) hazır olduğunu doğrulayın. Ubuntu VPS’e root olarak SSH ile bağlanıp Bash’te çalıştırın.

```bash
USERRTM_INSTALL_REF=v1.8.107 bash <(curl -fsSL https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel/v1.8.107/install.sh)
```

Yeni VPS’te kurulum **Ana panel** veya **VPN node** seçimini sorar. Mevcut ana panel ve node kurulumlarında rol otomatik algılanır. Otomasyon için betiğe `--panel` veya `--node` verilebilir.

Ana panel kurulumu VPN alan adını, sabit abonelik alan adını, Let's Encrypt e-postasını ve yönetici hesabını sorar. Abonelik alan adının A kaydı panel VPS’ine yönlenmelidir. Kurulum, VPN ve abonelik alan adları için TLS sertifikası alır ve mevcut müşteri verisini korur.

Sağlayıcı güvenlik duvarında 80/TCP (Let's Encrypt), VPN için 443/TCP ve 443/UDP, web paneli için 8443/TCP açık olmalı. Kurulum, VPN IP havuzuna göre NAT/FORWARD kurallarını servisin her açılışında uygular.

## Yönetilen VPN sunucuları ve yedek

1. Alan adının A kaydını node VPS’ine yönlendir. AAAA varsa aynı VPS’e ulaşmalı. Sağlayıcıda sertifika için TCP 80’i ve VPN portunu hem TCP hem UDP için aç.
2. **VPN sunucuları → Node ekle** ile ad, alan adı ve portu kaydet. Yeni node varsayılan olarak yalnızca atanan müşterilere açıktır. Bekleyen kaydı **Kuruluma devam et** ile kullanabilirsin.
3. Panelin ürettiği komutu yeni VPS’te root olarak çalıştır. Terminal istediğinde ayrı kopyaladığın tek kullanımlık kodu gir. DNS ve port uygunsa sertifika işlemi başlar. İlk kurulumda e-posta istenebilir. Gerektiğinde `sudo any-node certificate` ile tekrar dene. Kendi sertifikanı `sudo any-node certificate --files /tam/yol/fullchain.pem /tam/yol/privkey.pem` ile bağlayabilirsin.
4. **Hazır** olduğunda **Müşteri ekle** veya **Node erişimi** ile izinleri seçip önizlemeyi kontrol et. Genel erişime açık iki hazır node’u aktif ve yedek olarak seçebilirsin. **Yedeğe geç** elle çalışır. İsteğe bağlı otomatik geçiş ve profil yenileme ayrıntıları [sürüm notlarında](RELEASE-1.8.74.md).

Ana panel, birincil VPN VPS’i erişilemez olduğunda da kullanılacaksa paneli ve sabit abonelik alan adını ayrı, erişilebilir bir VPS’te tut. Birincil ve yedek VPN’leri farklı VPS’lerde çalıştır.

Node yaklaşık 15 saniye arayla müşteri adı, parola özeti, hesap süresi ve bağlantı sınırını eşitler. Panelde **Hazır**, node’un son bildirdiği TLS kontrolünü, NAT kurallarını ve hesap eşitlemesini ifade eder. Hedef ağdan erişimi bir müşteri cihazında dene. Bir node panele 10 dakika ulaşamazsa eşitleme yeniden kurulana kadar VPN hesaplarını devre dışı bırakır. Node’lar cihaz sınırını kendi VPN oturumlarına uygular.

### Aynı Node’u yeni VPS’e geçirme

1. **VPN sunucuları** ekranında mevcut Node’u düzenleyin. **Yeni VPS’e geç** seçeneğini kullanın. Yalnız IP değişikliği aynı sunucuda çalışan ajan içindir.
2. Alan adı ve yeni IPv4 adresini doğrulayın. Paneldeki tek kullanımlık kodu yeni VPS’te yalnız gizli isteme girin. Kodu komuta eklemeyin. Bekleyen kodu kaybettiyseniz aynı işlemden yenileyin. Eski kod geçersiz olur.
3. Kayıt başarıyla tamamlandıysa bir daha kayıt yapmayın. İlk eşitleme başarısız olursa güncel sonucu ve zamanlayıcının sonraki çalışmasını kontrol edin. Eşitleme veya sertifika kontrolü sürerken isteği iptal etmeyin.
4. Yeni VPS **Hazır** olduğunda DNS kaydını kontrol edin. Yeni bir adrese geçerken iki seçenek görünür. İkisi de Node kimliğini, müşteri atamalarını, abonelik sürelerini, parolaları ve cihaz sınırlarını korur.
   - **Güvenli geçiş** için onay verin ve sunucular ekranındaki pencereyi açık tutun. Panel açık oturumlar bittiğinde güncel durumu kontrol edip geçişi uygular. Pencereyi kapatırsanız bekleme durur ve VPS isteği saklanır.
   - **Hemen geçir** için eski ve yeni adresleri kontrol edin. **Kesintiyi kabul et ve geçir** ile onay verirseniz eski VPS çevrimiçiyken de oturumların bitmesini veya 65 saniye geçmesini beklemeden geçiş yapılır. Açık oturumlar aktarılmaz. Eski VPS’in panel erişimi iptal edilir. Eski oturumlar ajan eşitlemesine veya yerel yetki süresinin sonuna kadar devam edebilir.
5. Her iki seçenekte de panel hedefin hazır olduğunu, DNS’i ve TLS sertifikasını doğrular. İstek veya sunucu değiştiyse yeniden onay gerekir. Geçişten sonra yeni ajanın hesap eşitlemesini ve ilk müşteri bağlantısını kontrol edin. Aynı alan adı ve port korunuyorsa müşteriler mevcut profille yeniden bağlanabilir. Etkin veya yedek Node değiştirildiğinde mevcut otomatik geçiş ayarını yeniden kontrol edin.

Node’da eşitleme günlüğünü `sudo journalctl -u userrtm-node-sync.service -n 40` ile kontrol edebilirsin.

## Sürüm 1.7.17

- Gateway kurulumu panelden HTTP 403 alırsa terminalde ana panel VPS’inin IPv4 adresini sorar. IP’yi girince gateway HTTPS isteğini doğrudan o adrese yollar, sertifikayı komuttaki panel alan adına göre doğrular. IP yalnızca başarılı eşitlemeden sonra gateway’e kaydedilir. Bu ayar panelin genel DNS kaydını ve `/etc/hosts` dosyasını değiştirmez.
- Otomatik kurulumda `install.sh --gateway https://panel.example.com:8443 --panel-ip ANA_PANEL_IPV4` kullanabilirsin. WireGuard uç alan adı panel alan adıyla aynıysa gateway, WireGuard için de bu IP’yi kullanır. Ana VPS IPv4 adresi değişirse aynı komutla yeni adresi doğrula ve kaydet. Normal DNS çözümlemesine dönmek için `--panel-dns` kullan. Önceden elle eklediğin bir `/etc/hosts` kaydı varsa normal DNS’e dönmeden önce o satırı kaldır.
- Mevcut gateway’de resmi betiği `--gateway` ile tekrar çalıştır. Geçerli kayıt anahtarı ve WireGuard özel anahtarı kullanılır. HTTP 403 mesajı, varsa Cloudflare Ray kimliğini içerir. Paketi kurulu giriş VPS’ine uygulamak için gateway betiğini o sunucuda çalıştır.

## Sürüm 1.7.16

- Ana VPS’te v1.7.16 güncelleme betiğinin `--apply` seçeneğini kullan. Betik mevcut ocserv yapılandırmasını doğrular, değişen dosyaları root erişimli bir arşive yedekler ve panel sağlık kontrolü başarısız olursa önceki dosyaları geri yükler. v1.7.15 içindeki güncelleme düğmesi eski güncelleyiciyi çalıştırır. Yeni servis ayarlarını ve Certbot geçişini ilk kurulumda uygulamak için bu sürümün betiğini kullan.
- Varsayılan ocserv ve yönetilen giriş profillerinde boşta kalma ile toplam oturum süresi sınırları kaldırıldı. Eski 1800 saniyelik mobil DPD 300 saniyeye iner. UDP durduğunda TCP’ye geçiş, mevcut 1320 MTU koruması ve kısa bağlantı kesintilerinden dönüş için oturum çerezi korunur. Özel kullanıcı/grup politikaları ve kayıtlı hesap süreleri uygulanmaya devam eder.
- DNS değişiklikleri ve mevcut panelin yönettiği sertifika yenilemeleri ocserv’e yeniden yükleme sinyali gönderir. Yeni tünel alan adı eklendiğinde veya kimlik doğrulama değiştiğinde servis yeniden başlatılması gerekebilir. ocserv hata ile kapanırsa systemd tekrar başlatmayı dener.
- Cisco Secure Client’a mevcut abonelik linkindeki **XML profili** yeniden içe aktar. Profil ağ kaybı ve uyku dönüşünde otomatik yeniden bağlanmayı ister. İstemcinin yeniden bağlanabilmesi için ağ erişiminin geri gelmesi ve oturumun hâlâ geçerli olması gerekir. Telefon uygulamayı zorla kapatırsa veya yeniden giriş gerekiyorsa kullanıcı müdahalesi gerekebilir.
- **VPN bağlantı teşhisi** ekranı yapılandırılmış yeniden bağlanma süresini, ağ değişiminde dolaşım ayarını, varsayılan oturum sınırlarını ve ana ocserv servisinin otomatik yeniden başlatma sayısını gösterir.

## Sürüm 1.7.15

- **Ayarlar → VPN bağlantı teşhisi** bölümünde otomatik WireGuard girişini seç. **Bağlantıyı test et** son WireGuard el sıkışmasını ve aktarımını, VPN oturumlarındaki DTLS/TLS sayısını, gateway CPU/RAM kullanımını ve arayüz sayaçlarını gösterir. 443/TCP ve 443/UDP hızları son iki gateway raporu arasındaki gözlemlerdir.
- **Detaylı hız testi** ana VPS ile gateway arasındaki özel WireGuard hattını ölçer. TCP ve UDP her iki yönde sırayla 5 saniye çalışır. TCP üst sınırı 75 Mbps, UDP test hızı 35 Mbps’dir. TCP alıcı hızı ve yeniden iletimler, UDP alıcı hızı, paket kaybı ve jitter, boşta ve indirme sırasında ICMP gecikmesi gösterilir. Telefonun VPN hızını ölçmek için cihazda aynı Speedtest sunucusuyla karşılaştır.
- Özel WireGuard adresine ICMP yalnızca kayıtlı eşlerden ve hız sınırlı olarak kabul edilir. TCP/UDP 5202 yalnızca test seçilen eş için çalışırken açılır. iperf3 ana WireGuard adresine bağlanır. Panel aynı anda tek test çalıştırır ve 95 saniye sonra işlemi sonlandırır. Sağlayıcı güvenlik duvarında 5202 açmak gerekmez. Ayrı bir yerel güvenlik duvarı kullanıyorsan test için verilen hata ayrıntısını kontrol et.
- Ana paneli web arayüzünden güncelle. **v1.7.14 ve önceki gateway’ler** hız testini başlatan komutu tanımadığından mevcut giriş VPS’inde resmi kurulum betiğini **bir kez** aynı panel adresiyle ve --gateway seçeneğiyle yeniden çalıştır. Kurulu kayıt ve WireGuard anahtarı kullanılır. Ana VPS’te iperf3 eksikse resmi betiği --tunnel-hub ile bir kez çalıştır. Güncel kurulumlar bu paketlerle birlikte gelir.
- Otomatik giriş 1320 MTU korumasını kullanır. TCP MSS sınırı yalnızca yönlendirilen VPN TCP bağlantılarında uygulanır. Eski ocserv sürümlerinde giriş ana VPN’in UDP portunu devralır. Özel DPD ve zaman aşımı ayarları korunur. Giriş yapılandırması değiştiğinde ocserv doğrulamadan sonra yeniden başlar ve başlatma hatasında önceki dosya geri yüklenir.

## Sürüm 1.7.11

- Ubuntu’nun eski ocserv sürümlerinde otomatik tünellerin TLS sertifikasını yüklemek için her girişe ana VPN’in kimlik doğrulama, adres havuzu, DNS, rota ve kullanıcı ayarları uygulanır. Güncellemeden sonra mevcut tünel kaydı, WireGuard anahtarları ve geçerli sertifika kullanılır. Yeni yapılandırma yüklenirken VPN servisi kısa süre yeniden başlar.
- Sertifika alma ve VPN servisine yükleme hataları panelde ayrı mesajlarla gösterilir. Yükleme hatasının ayrıntısı ana panelde `sudo journalctl -u userrtm-tunnel-hub.service -n 30` komutuyla görülebilir.

## Sürüm 1.7.10

1. Ana paneli güncelle. **VPN tüneli → Yeni tünel ekle → Ana panele otomatik tünel** bölümünde ana panel kurulum komutunu kopyala ve ana panel VPS’inde bir kez çalıştır (`--tunnel-hub`). Bu VPS’te `51821/UDP` erişimine izin ver. Varsayılan WireGuard uç adresi ana VPN alan adıdır. Farklı bir genel IPv4 adresi gerekirse kurulum komutuna `--tunnel-hub ANA_PANEL_IPV4` ver.
2. Paneli yenile ve giriş VPS’inin alan adını ve genel IPv4 adresini kaydet. Alan adının doğrudan **A** kaydı giriş VPS’inin IPv4 adresine çözülmeli. Bu IPv4 tünel kurulumu için giriş adında **AAAA** kaydını kullanma. Giriş VPS’inde `80/TCP`, `443/TCP` ve `443/UDP` erişimine izin ver. Giriş VPS’inde TCP 80 ve 443 ile UDP 443 tünele ayrılır. Özel güvenlik duvarı kullanıyorsan bu akışların WireGuard arayüzüne yönlendirilmesine izin ver.
3. **Giriş kurulum komutunu kopyala** düğmesinden aldığın komutu giriş VPS’inde çalıştır. Panelin o kayıt için gösterdiği anahtarı terminal isteyince yapıştır. Kurulum tünel adresini ve WireGuard eşi bilgisini alıp 443 TCP/UDP ve ACME HTTP doğrulamasını yapılandırır. Her yeni giriş VPS’i kendi kayıt anahtarını kullanır ve aynı ana VPN çıkışını paylaşabilir.
4. Panel 80/TCP üzerinden Let's Encrypt HTTP-01 doğrulaması yapar. Certbot her giriş alan adı için ayrı sertifika alır ve `certbot.timer` ile yeniler. Ana panel VPN sunucusu gelen TLS alan adına göre ilgili sertifikayı sunar. Yeni VPN sanal sunucusu yüklenirken servisin yeniden başlatılması gerekebilir. Doğrulamadan sonra **Aktif VPN sunucusu** ve **Yedek VPN sunucusu** alanlarında girişleri seçebilirsin. **Yedeğe geç** seçilen yedeği etkinleştirir.
5. Müşteri aynı kurulum linkini açtığında **Bağlan** yeni aktif adresi kullanır. XML ve kurulum yardımında doğrulanmış giriş adresleri de listelenir. Eski XML profillerini kullanan müşteri aynı linkten içeriği yeniden içe aktarabilir.

**Sil** giriş VPS’inden yönlendirmeyi durdurmasını ister. **Panel kaydını kaldır** giriş VPS’i çevrimdışı olsa bile kaydı ve anahtarı iptal eder. Otomatik tünelin WireGuard eş kaydı ana çıkıştan da kaldırılır. Daha önce elle kurulmuş giriş VPS’i panelden iptal yanıtını aldığında eski yönlendirmeyi kapatır. Eski giriş anahtarı iptal edildikten sonra aynı VPS’te güncel `--gateway` komutunu çalıştırarak yeni kayıt anahtarını girebilirsin.

## Sürüm 1.7.9

- **VPN tüneli** kartında çıkış sertifikası doğrulanamadığında **TLS kurulum komutunu kopyala** düğmesi görünür. Komutu çıkış VPS’inde çalıştır. `install.sh --tunnel-setup GİRİŞ_DOMAINI`, mevcut WireGuard kurulumunu kullanır veya çıkışı kurar. Certbot ile çıkış ve giriş alan adlarını kapsayan sertifikayı alıp ocserv’e uygular. `userrtm-tunnel` mevcut sertifika ayarını ve yeni sertifikanın adlarını kontrol eder. Uygulama sırasında ocserv yeniden başlayabilir.
- Elle DNS doğrulamasında Certbot’un gösterdiği TXT kayıtlarını ekle. Cloudflare DNS kullanıyorsan `--cloudflare-credentials /root/cloudflare.ini` ekleyerek doğrulamayı otomatikleştirebilirsin. Dosya root’a ait ve `0600` izinli olmalı, `dns_cloudflare_api_token` değeri yalnızca gerekli DNS bölgelerine yetki vermeli. Certbot bu dosyayı yenilemede kullanır. Elle doğrulanan sertifikayı süre dolmadan aynı komutla yenile.
- Yeni bir giriş VPS’i için önce `--gateway` ile kurulum yap. İlk çıkış kurulumunda gösterilen WireGuard IP ve açık anahtarı paneldeki tünel kartına gir. Tünel doğrulandıktan sonra **Aktif VPN sunucusu → VPN tüneli** seçimini kaydet.

## Sürüm 1.7.8

- **VPN sunucuları → Aktif VPN sunucusu** altında **Ana panel sunucusu** veya hazır bir node seç. Ana panel seçimi kurulu VPN’in alan adını ve portunu, node seçimi o node’un alan adını ve portunu kullanır. Müşteri aynı kurulum linkini yeniden açıp **Bağlan** düğmesine dokunur. Kart, müşteriye gösterilen VPN adresini de gösterir.
- Ana panel veya hazır bir node yedek olarak seçilebilir. **Yedeğe geç** seçimi etkinleştirir. Her doğrudan VPN sunucusu kendi alan adı için geçerli TLS sertifikası kullanır. Bir node’un ilk sertifikasını kendi VPS’inde `sudo any-node certificate` ile kur.
- Bir giriş VPS’i kullanacaksan **VPN tüneli** seçeneği tünel doğrulandıktan sonra aktif sunucu listesinde görünür. 1.7.7’den güncellenirken mevcut yayınlanan adres kullanılır. Yeni seçim kaydedildikten sonra kurulum linki o seçimi kullanır.

## Sürüm 1.7.7

- Ana paneli güncelle ve giriş VPS’inde kurulum betiğini yeniden `--gateway` ile çalıştır. Ardından **VPN tüneli** bölümünde çıkışın WireGuard IP’sini ve çıkış VPS’inde `sudo wg show userrtm public-key` ile aldığın açık anahtarı gir. Giriş VPS’i eşi kaydedip bağlantıyı doğrular. Eş daha önce eklenmişse anahtarı tekrar girmek gerekmez.
- **Sil**, giriş VPS’i yönlendirmeyi durdurduğunu bildirdiğinde paneldeki tünel kaydını kaldırır ve kayıt anahtarını iptal eder. Daha önce çıkış uygulanmamış ve hiç çıkış isteği gönderilmemiş bir kayıt hemen kaldırılabilir. Yeniden kayıt için panelde domaini kaydet ve giriş VPS’inde `--gateway` kurulumunda yeni kayıt anahtarını gir.

## Sürüm 1.7.6

- **VPN sunucuları → VPN tüneli** ekranında kayıt onayı, WireGuard kontrolü, dış TLS doğrulaması ve son durum ayrı ayrı gösterilir. Başarılı doğrulama, yeniden deneme ve gecikme durumları aynı ekranda görünür.
- Dış DNS ve TLS kontrolü diğer panel işlemlerini bekletmez. IPv4 girişinde IPv4 DNS ve erişim kontrolü yapılır. Giriş VPS’i doğrulama sonucunu bir sonraki zamanlayıcıyı beklemeden bildirir.
- Önce ana paneli güncelle. Giriş VPS’inde güncel kurulum betiğini yeniden `--gateway` ile çalıştır. Var olan kayıt ve WireGuard anahtarları kullanılır. Giriş VPS’inde `sudo systemctl start userrtm-tunnel.service` ile doğrulamayı hemen çalıştırabilirsin.

## Sürüm 1.7.5

### VPN tüneli

1. Ana paneli güncelle. **VPN sunucuları → VPN tüneli** bölümünde müşterilerin bağlanacağı giriş domainini kaydet ve kayıt anahtarını kopyala. Domainin IPv4 A kaydını giriş VPS’ine yönlendir. Bu giriş IPv4 kullanır.
2. Ayrı Ubuntu giriş VPS’inde kurulum betiğini `--gateway` ile çalıştır. Panel HTTPS adresini ve kayıt anahtarını gir. Sağlayıcı güvenlik duvarında `443/TCP`, `443/UDP` ve `51820/UDP` erişimini aç. Kurulumun gösterdiği WireGuard açık anahtarını al.
3. Çıkış olarak kullanacağın ana panel VPS’inde ve varsa yönetilen node VPS’lerinde aynı kurulum betiğini `--tunnel-exit` ile çalıştır. Giriş adresini, WireGuard açık anahtarını ve her çıkış için ayrı IPv4 adresi gir. Örneğin ana panel için `10.77.0.2`, node için `10.77.0.3`. Bu özel IP ağı başka bir yerel ağla çakışmamalı.
4. Aktif çıkışı panelden seçerken çıkış sunucusunun açık anahtarını gir. Eşi elle eklemek için giriş VPS’inde `sudo userrtm-tunnel add-peer ÇIKIŞ_WG_IP ÇIKIŞ_WG_AÇIK_ANAHTARI` çalıştırabilirsin. Giriş VPS’i `443/TCP` ve `443/UDP` akışlarını seçilen çıkışa aktarır. Sağlayıcı veya yerel güvenlik duvarında yönlendirme politikası varsa WireGuard arayüzüne doğru bu iki akışa izin ver.
5. Çıkış VPS’inde `install.sh --tunnel-setup GİRİŞ_DOMAINI` komutuyla TLS sertifikasını edin ve uygula. Elinde iki alan adını kapsayan geçerli bir sertifika varsa `sudo userrtm-tunnel certificate GİRİŞ_DOMAINI /tam/yol/fullchain.pem /tam/yol/privkey.pem` ile uygulayabilirsin.
6. Panelde **VPN tüneli → VPN çıkış sunucusu** alanında ana paneli veya yönetilen node’u seç, ilgili WireGuard IP’sini gir ve **Çıkışı uygula**. Giriş domaini doğrulandıktan sonra **Aktif VPN sunucusu** listesinden **VPN tüneli** seçeneğini kaydet. Mevcut müşteriler kurulum linkini yeniden açarak giriş domainiyle bağlanabilir. Ardından tünelin çıkış sunucusu değiştiğinde aynı giriş domaini kullanılır.

VPN oturumlarını seçilen çıkış sunucusu yönetir. Gateway yönlendirme için kaynak NAT kullandığından çıkış sunucusu istemcilerin bağlantı IP’si olarak girişin WireGuard IP’sini görür. Yeni çıkışı önce bir test hesabıyla TCP ve UDP üzerinden doğrula. Çıkış değişiminde açık VPN oturumları yeniden bağlanabilir.

### SSL e-postası

Panel kurulumu, terminal menüsünde sertifika genişletme ve node sertifika kurulumu aynı kayıtlı Let's Encrypt e-postasını kullanır. Bir VPS’te e-postayı önceden ayarlamak için `sudo /usr/local/sbin/ocserv-panel-helper --acme-email E_POSTA` çalıştır. Node’da yardımcı komut `/usr/local/sbin/ocserv-node-connectivity` yolundadır. İlk kurulumda `USERRTM_ACME_EMAIL` ortam değişkeni de kullanılabilir.

## Sürüm 1.7.4

- **VPN sunucuları** ekranı yönetilen node’un kurulu sürümünü gösterir. Yeni sürüm yayımlandığında ilgili karttaki **Node’u güncelle** düğmesini kullan. İstek bir sonraki eşitlemede o node’a gider. Sonucu aynı karttan takip et.
- 1.7.3 ve önceki kurulumlarda bu özelliği açmak için ana paneli güncelle, ardından mevcut node VPS’lerinde kurulum betiğini bir kez `--node` ile çalıştır. Kurulu node bilgileri ve sertifikası kullanılır. Yeni node kurulumları panelden güncellemeye hazır gelir.
- Panelden yapılan node güncellemesi resmi GitHub paketini doğrular ve node bileşenlerini birlikte değiştirir. Yazılım güncellemesi ocserv’i yeniden başlatmaz ve VPN yapılandırmasına dokunmaz.

## Sürüm 1.7.3

- **Müşteriler → Oturumu kapat** seçilen müşterinin açık oturumlarını sonlandırır. Yönetilen node’daki işlem güncel oturum raporuna göre sıraya alınır ve bir sonraki node eşitlemesinde çalışır. Müşteri aynı anahtarla yeniden bağlanabilir.
- Ana panel ve node kurulumları 30 saniyelik keepalive ve UDP trafiği duraksadığında 25 saniyelik TCP geri dönüşü ayarını uygular. Özel rotalar, mobil DPD süresi, kimlik doğrulama ve TLS ayarları korunur.
- 1.7.2’den web üzerinden güncelledikten sonra **Ayarlar → VPN bağlantı teşhisi → Bağlantıyı test et → VPN trafiğini onar** ile ana VPN’nin ayarlarını uygula. Kurulum betiğini `--panel` ile çalıştırmak da güncellemeyi ve ayarları birlikte uygular.
- Mevcut node’larda güncel kurulum betiğini `--node` ile yeniden çalıştır. VPN ayarları değiştiğinde ilgili VPN servisi yeniden başlar ve müşterilerin yeniden bağlanması gerekebilir.

## Sürüm 1.7.2

- Müşteriler ekranı ana sunucu ile yönetilen node’ların oturumlarını ve trafiğini birleştirir. Her node’un hızı kendi ardışık ölçümleri arasındaki süreyle hesaplanır. Node raporu gecikirse panel bağlantı durumunu bilinmiyor olarak gösterebilir.
- Önce ana paneli güncelle. Ardından mevcut node’larda kurulum betiğini `--node` seçeneğiyle yeniden çalıştır. Böylece kullanıcı başına oturum ve hız raporları gönderilir. Mevcut node kayıtları ve anahtarları kullanılır.
- Yönetici girişinde **UserrTM Servers** başlığı gösterilir.

## Sürüm 1.7.1

- **Ayarlar → VPN bağlantı teşhisi** menüsünde ana paneli, birincil veya yedek VPN adresini ya da kayıtlı bir node’u seçebilirsin. Alan adı, TCP erişimi ve TLS sertifikası ana panelden kontrol edilir. Yönetilen node’ların iç kontrolleri son güncel node raporundan gelir.
- Kayıt anahtarı şifreli saklanır. Node kartındaki göz düğmesiyle tekrar açıp kopyalayabilirsin. Daha önce bağlanmış bir node’un mevcut anahtarı, ilk eşitlemesinde panele kaydedilir. 1.7.0’da açılmış ve hiç bağlanmamış bir kayıt için göz düğmesi yeni bir anahtar üretir.
- Node kartlarında toplam VPN trafiği, CPU, RAM ve açık oturumlar görünür. Mevcut node’da ölçümleri açmak için aynı kurulum betiğini **VPN node** olarak yeniden çalıştır. Trafik birikimi ölçüm etkinleşince başlar.
- Sayfalar, dil, tema ve çıkış üst menüye taşındı. Ortak kurulum linki düğmeyle kopyalanır ve yeni müşteriler listenin başında görünür.

## Sürüm 1.6.16

- Web girişini açarken ocserv bir PAM hizmet adı seçmeyi desteklemiyorsa panel varsayılan ocserv PAM hizmetini kullanır. Önceki PAM ayarı yedeklenir ve web girişi kapatıldığında geri yüklenir. 1.6.15’te `Unknown option 'service'` görülmüşse güncellemeden sonra **sudo any → 9 → Aç** seçeneğini yeniden çalıştır.

## Sürüm 1.6.15

- Kişisel kurulum sayfası, web girişi etkinse AnyConnect’e iki dakika geçerli tek kullanımlık bir giriş kodu aktarır. Uygulama doğrudan açıldığında müşteriler mevcut VPN parolalarıyla giriş yapar.
- Sunucuda **sudo any → 9 → Aç** ile web girişini etkinleştir. Ayar VPN servisini yeniden başlatır. Standart panel yapılandırması desteklenir. Kod, yalnızca bu VPS’in aktif VPN adresi ve portu kullanıldığında kişisel sayfada üretilir. Diğer sunucularda ve ortak kurulum sayfasında mevcut parola akışı kullanılır.

## Sürüm 1.6.14

- **Bağlan**, aktif sunucunun bağlantısını Cisco Secure Client’ta seçer veya oluşturur ve VPN bağlantısını başlatır. Kişisel sayfa kullanıcı adını aktarır. **Parolayı kopyala** düğmesi VPN parolasını uygulamaya yapıştırmak için kullanılabilir.
- Kurulum sayfası yeniden açıldığında ve tarayıcıda tekrar görünür olduğunda aktif sunucu adresini alır. Cisco bağlantı adlarının benzersiz olmasını istediği için, uygulamada **UserrTM Servers** adının yanında sunucu adresine bağlı kısa bir kod görünür. Elle bağlantı ayarları ve XML, bağlantı yardımında bulunur.

## Sürüm 1.6.13

- Android ve iPhone/iPad’de **AnyConnect’e ekle**, paneldeki etkin VPN adresini **UserrTM Servers** adıyla doğrudan ekler. XML profili isteğe bağlıdır.
- VPN adresi değiştiğinde aynı kurulum bağlantısını yeniden aç. Sayfadaki güncel adresi kopyalayıp Cisco Secure Client’ta mevcut bağlantının **Sunucu Adresi** alanına yapıştır. Cisco aynı adlı bağlantının üzerine yazmayı ve web sayfasından bağlantı silmeyi desteklemez.

## Sürüm 1.6.12

- Kişisel kurulum sayfasında **VPN parolası** ve **Parolayı kopyala** her zaman görünür. Parola kaydı eksikse sayfa bunu belirtir ve kopyalama düğmesi pasif görünür. Panelde müşteri kartı, mevcut parolayı yeniden kaydedip yeni kişisel linki kopyalamayı hatırlatır.

## Sürüm 1.6.11

- iPhone ve iPad’de **AnyConnect’e ekle**, etkin sunucu için doğrudan bir VPN bağlantısı oluşturur. iOS rehberinde elle eklemek için sunucu adresi de yer alır. Android’de **AnyConnect’e ekle** ve **Aboneliği yenile** XML profilini içe aktarmaya devam eder.
- Kişisel sayfada kayıtlı VPN parolası ve **Parolayı kopyala** düğmesi gösterilir. Eski bir hesapta kayıt eksikse **Müşteriler → Şifre** bölümünde bilinen parolayı yeniden kaydet ve müşteriye yeni kişisel linki gönder.

## Sürüm 1.6.10

- Ortak ve kişisel kurulum sayfalarında Android ve iPhone/iPad için ayrı bağlantı yardımı var. Telefonun işletim sistemine uygun rehber otomatik açılır ve seçilen dilde gösterilir.
- Kurulum sayfasının üstündeki mor U simgesi kaldırıldı.

## Sürüm 1.6.9

- Kurulum sayfasının üst kısmında yuvarlak **Bağlan** düğmesi yer alır. Çevresindeki kısa animasyon, cihazın hareket azaltma tercihine uyar.
- Kişisel sayfada AnyConnect bağlantı ekranına kullanıcı adı aktarılır. Müşteri **Parolayı kopyala** seçeneğiyle VPN parolasını alıp uygulamada yapıştırabilir.

## Sürüm 1.6.8

- Ortak ve kişisel kurulum sayfaları tarayıcının dil tercihine göre Türkçe, Rusça, İngilizce veya Türkmence açılır. Sağ üstteki menüden yapılan seçim sonraki ziyaretlerde hatırlanır.
- **AnyConnect’e bağlan**, profili ekledikten sonra seçili VPN adresiyle uygulamada bağlantıyı başlatır. İstenirse VPN giriş bilgileri uygulamada girilir.

## Sürüm 1.6.7

- **Müşteriler → Ortak kurulum linki** tüm müşteriler için `/setup` sayfasını açar. **AnyConnect’e ekle** ve **Aboneliği yenile** düğmeleri Cisco Secure Client’ta güncel XML profilinin içe aktarılmasını ister.
- **Kişisel linki kopyala**, müşteriye özel kurulum sayfasını verir. Oluşturulan veya panelden parolası yenilenen hesaplarda sayfada kullanıcı adı ve VPN parolası görünür. Bir parola değişikliğinden sonra müşteriye yeni kişisel linki gönder. Eski hesapların yalnızca parola özeti mevcutsa, kişisel sayfada parola gösterilmesi için panelden yeni parola belirle.
- Kişisel sayfanın linki parolayı görmeye yetki verir. Linki ilgili müşteriye özel gönder. ocserv girişleri parola özetiyle doğrular. Kurulum sayfası için tutulan parola kopyası ayrıca şifrelenir.

## Sürüm 1.6.6

- **Müşteriler → Ortak profil linki** bütün müşteriler için aynı `/profile.xml` adresini gösterir. Yeni müşteri oluşturulduğunda da bu link, kişiye ait VPN giriş bilgileriyle birlikte kopyalanır.

## Sürüm 1.6.5

- Müşteri listesindeki yenile düğmesi listeyi ve canlı bağlantı durumunu günceller. Müşteri profilleri ve bağlantıları korunur.
- **Toplam anahtar** kartı açık oturumların toplam indirme ve yükleme hızını gösterir. Eksik sayaçlar varsa ölçülebilen hız kısmi olarak işaretlenir. Toplam ve müşteri hızları, değere göre bps, Kbps, Mbps veya Gbps olarak gösterilir.

## Sürüm 1.6.4

- Müşteri listesi ve cihaz detayları, AnyConnect’in bildirdiği bilinen iPhone donanım kodlarını model adına dönüştürür. Örneğin `iPhone19,2` için **iPhone 18 Pro** görünür. Açık oturumlar ve kayıtlı son cihaz bilgisi aynı eşleştirmeyi kullanır. Eşleştirme sunucuda yerel olarak çalışır.

## Sürüm 1.6.3

- Çevrimiçi müşteri satırında güncel indirme hızı görünür. Satırı açınca indirme ve yükleme hızı ile ölçüm aralığı gösterilir. Sayaçlar iki ölçümde de mevcutsa hız Mbps olarak hesaplanır.
- Panel mevcut bağlantı sorgusunu kullanır. Hesaplama tarayıcıda yapılır ve ilk değer genellikle 12 saniye sonra gelir.

## Sürüm 1.6.2

- Silme, durdurma, süre, cihaz sınırı, şifre ve VPN’i yeniden başlatma pencereleri panel içinde açılır. Telefonda alttan kayar, masaüstünde ortada açılır ve hareket azaltma ayarına uyar.
- **CPU kullanımı**, düzenli ölçümler arasındaki ortalamayı ve ölçüm süresini gösterir. **RAM kullanımı** ayrı kartta görünür.

## Sürüm 1.6.1

- **Son bağlantı**, bağlantı kaydı eksik olsa bile açık oturumlarda ocserv'in bildirdiği başlangıç saatini gösterir. Oturum kapanırken sunucu süre bilgisi verirse başlangıç saati geçmişe kaydedilir. Önceden kapanmış ve başlangıç bilgisi kaydedilmemiş oturumlar için saat bilinmeyebilir.
- Çevrimiçi oturum model bildirmezse varsa son bildirilen model ayrı etiketle gösterilir. AnyConnect uygulama sürümü Android sürümü olarak yorumlanmaz.
- VPS CPU yüzdesi ve RAM kullanımı ayrı kartlarda görünür.

## Sürüm 1.6.0

- Müşteri ekranı aktif ve toplam hesapları, çevrimiçi kullanıcı ve oturumları, kayıtlı profil anahtarlarını, toplam ve açık oturum trafiğini, VPS belleğini gösterir.
- Mobil ve masaüstünde kısa müşteri satırına tıklayarak kalan süre, trafik, son bağlantı ve ayrılma, cihaz bilgisi ve işlemler açılır. **Toplu anahtar** seçilen etkin profillerin bağlantılarını kopyalar.
- Cihaz modeli ve işletim sistemi istemcinin gönderdiği bilgilerle sınırlıdır. Bağlantı geçmişi kaydın etkinleşmesinden sonra oluşur. Mevcut özel ocserv bağlantı/ayrılma betikleri korunur. İlk güncelleme, kayıt işleyicisini etkinleştirmek için VPN servisini kısa süre yeniden başlatabilir.

## Sürüm 1.5.2

- **Varsayılan VPN DNS’ini uygula** kurulumdaki Cloudflare (1.1.1.1) ve Google (8.8.8.8) adreslerini VPS üzerinden test eder ve yanıt verenleri kaydeder. İkisi de yanıt vermezse DNS değişmez.
- **Panel güncellemesi** sunucudan bildirilen indirme, doğrulama, kurulum, yeniden başlatma ve açılış kontrolü aşamalarını gösterir. Sonuç, panel yeniden açıldıktan sonra da görünür. Çubuk, indirilen baytları değil tamamlanan aşamaları gösterir.

## Sürüm 1.5.1

- **Sürümü kontrol et** GitHub'dan yeniden sorgular ve sonucu son kontrol saatiyle gösterir.
- **VPN bağlantı teşhisi** her DNS adresi için yanıt durumunu gösterir. Hiçbir DNS yanıt vermiyorsa **VPN DNS’ini onar** düğmesi VPS’ten yanıt veren genel DNS adreslerini kullanır. Mevcut DNS yeniden denemede yanıt verirse, ya da alternatiflerden hiçbiri yanıt vermezse ayarlar değiştirilmez. DNS değişirse VPN kısa süre yeniden başlar ve müşteriler yeniden bağlanır.

## Sürüm 1.5.0

- **Müşteriler** ekranı hesap durumunu ve canlı bağlantıyı ayrı gösterir. Kalan süre, indirme ve yükleme, bağlı oturum sayısı ve kullanımda olan TLS/TCP veya DTLS/UDP taşıması görünür. Sayaç bu sürüm kurulduktan sonra ölçmeye başlar ve yalnızca bu VPS'i kapsar. Normal kapanan oturumların toplamı diske yazılır. Ocserv'de özel bir disconnect script'i varsa korunur ve bu durumda yalnızca açık oturumların trafiği görünür. Sunucu aniden kapanırsa son açık oturumun son değerleri kaybolabilir.
- **Ayarlar → VPN bağlantı teşhisi** IPv4 yönlendirme, tünel rotası, NAT, TCP paket boyutu, VPN DNS, VPS HTTPS çıkışı ve VPN UDP dinleyicisini kontrol eder. **Yönlendirmeyi onar** tünelin IPv4 kurallarını uygular. Bu kontroller VPS üzerinden yapılır. iPhone'daki Wi-Fi/4G, sağlayıcı UDP erişimi ve uygulama performansı cihazda ayrıca denenmelidir.
- **Ayarlar → Panel güncellemesi** kurulu sürümü ve GitHub `main` dalındaki `VERSION` değerini gösterir. `main` üzerinde sürüm arttığında üstte bir bildirim çıkar. Yeni sürümü panelden yüklemek için düğmeye bas. Güncelleme panel portuna, müşteri verilerine veya abonelik adresine dokunmaz. Kurulum sonrası panel açılmazsa önceki dosyalar geri yüklenir. Python bağımlılıkları değişen sürümler sunucudan ayrıca kurulmalıdır.

Mevcut 1.4.x kurulumuna 1.5.0'ı bir kez sunucudan kurmak gerekir. Bu ilk geçiş VPN'i kısa süre yeniden başlatabilir. ZIP paketinden, dosyaları açtıktan sonra `sudo bash scripts/install-core.sh` çalıştır. Mevcut kurulum algılanırsa domainler ve yönetici bilgileri yeniden istenmez.

## Sürüm 1.4.0

- Yeni müşterinin süresi gün sayısıyla veya takvimden bitiş tarihi seçerek ayarlanabilir; sınırsız seçenek de bulunur.
- Müşterinin süresi sonradan aynı seçeneklerle değiştirilebilir.
- Panel dili Türkçe, Rusça veya İngilizce seçilebilir ve seçim tarayıcıda saklanır.
- Paneldeki işlemler içerikleri arka planda günceller; tam sayfa yenilemesi gerekmez. Panelde açılış, modal, müşteri satırı ve işlem bekleme animasyonları bulunur.
- Sürüm numarası statik dosya adreslerine eklenir; yeni kurulumdan sonra tarayıcının eski arayüz dosyalarını kullanma ihtimali azaltılır.

Takvimde seçilen tarih, paneli açan yöneticinin yerel saatine göre o günün sonuna kadar geçerlidir. Gün sayısı 1–3650 aralığındadır.

## Sürüm 1.3.0

- Ayrı, sabit abonelik taban adresi: müşteri profil linkleri panel alan adı/VPN uç domain'inden bağımsız kalır.
- Birincil ve yedek VPN domain/IP ile port tanımlama; XML profilinde ikisi de gösterilir, seçilen aktif uç ilk sırada yer alır.
- Token korumalı REST API: bayi/satıcı panelinden müşteri ve AnyConnect sunucusu yönetimi.
- `sudo any` terminal menüsü: durum, uç/abonelik ayarları, panel yönetici adı/şifresi, web portu, API tokenı ve kaldırma.
- Panel sürümü arayüzde ve `VERSION` dosyasında tutulur.

## Sürüm 1.7.21

- Doğrudan IPv4 rotaları açıksa ortak ve kişisel Cisco Secure Client profillerine `LocalLanAccess` yazılır. Kurulum sayfasından güncel XML profilini içe aktar ve VPN’e yeniden bağlan. Doğrudan erişimi kapatırsan sunucu bir sonraki bağlantıda bu rotaları göndermez.

## Sürüm 1.7.20

- **Ayarlar → Türkmenistan ve yerel IPv4 trafiği** bölümünde paylaşılan 84 IPv4 aralığını telefonun kendi bağlantısına yönlendirebilirsin. Ayar ana sunucu ile ana sunucuda sonlanan yönetilen giriş tünellerine uygulanır. Değişikliği almak için VPN’e yeniden bağlan.
- **WhatsApp medya DNS’ini onar** düğmesi VPS’ten hem genel DNS çözümlemesini hem WhatsApp medya alan adını sınar. Çalışan adresleri korur, yanıt vermeyenleri çıkarır ve uygun yedek adresleri ekler. DNS değişikliği yönetilen giriş tünellerine de uygulanır.
- VPN bağlantı teşhisi, WhatsApp medya adresinin DNS çözümlemesini ve VPS’ten TLS erişimini gösterir. Sesli mesaj yükleme süresini telefonda ölç.

## Sürüm 1.7.18

- Abonelik alan adı, Fly.io gibi bir HTTPS ters proxy üzerinden aynı panele yönlenebilir. Panel, dış sertifikayı ve profil isteğinin bu panele ulaştığını doğrular.
- Ana abonelik adresi, ortak ve kişisel kurulum bağlantılarına ve XML adreslerine uygulanır. Müşteri anahtarları ile VPN uçları korunur.

## Sabit abonelik ve yedek VPN

Web panelinde **Ayarlar → Sabit abonelik ve VPN sunucuları** bölümünde şunları gir:

- Ana abonelik adresi, örneğin `https://subscription.example.org:8443`
- Birincil ve yedek VPN domain/IP ve portları
- Profilde önce gösterilecek aktif uç

Sabit abonelik adresi, doğrudan paneli veya geçerli HTTPS sertifikası olan bir ters proxy’yi gösterebilir. Proxy, `/setup`, `/setup/<anahtar>`, `/profile.xml` ve `/customer-profile/<anahtar>.xml` isteklerini aynı panele iletmelidir. Panel, `/profile.xml` üzerindeki sorgu parametresiyle yönlendirmeyi doğrular. Doğrudan bu VPS’e yönlenen yeni bir alan adı için `sudo any` menüsünden yerel sertifika almayı seçebilirsin.

Panel **Ortak kurulum linki** alanında kayıtlı ana abonelik adresine `/setup` ekler. Örneğin `https://subscription.example.org:8443/setup` bütün müşterilere verilir. Adres kaydedilene kadar yeni müşteri oluşturulamaz.

Abonelik alan adını değiştirdiğinde paneldeki ortak ve kişisel bağlantıların alan adı güncellenir. Daha önce müşteriye gönderilmiş bağlantının yeni alan adını kullanması için güncel bağlantıyı paylaş.

VPN ucu değiştiğinde ortak link sabit kalır. Link açıldığında XML en son kayıtlı aktif VPN ucunu ve varsa yedek ucu gösterir. Aktif ucu panelden değiştirdikten sonra müşteri aynı URL'yi yeniden içe aktarmalıdır. Profilde iki sunucu da önceden varsa müşteri AnyConnect sunucu listesinden yedeği seçebilir.

Bu bölümde IP veya alan adıyla elle verilen uçlar kendi müşteri hesaplarını kullanır. Hesapların ana panelden otomatik eşitlenmesi için VPS’i **VPN sunucuları** bölümünde yönetilen node olarak kaydet.

## Satıcı/bayi API'si

API, HTTPS üzerinden Bearer kimlik doğrulaması kullanır. Erişim anahtarını yalnızca güvenilir bayi sunucusunun gizli ayarlarında saklayın. Anahtarı URL, tarayıcı kodu, GitHub veya müşteri profiline eklemeyin.

Örneklerdeki alan adları ve hesap alanları yer tutucudur. Bayi API’si panelin HTTPS adresi altında `/api/v1` yolunu kullanır.

| İşlem | Yöntem ve uç |
|---|---|
| Bağlantı/sürüm/uç durumu | `GET /health` |
| Birincil/yedek ağ ayarları | `GET /network` |
| Uç ayarlarını değiştir | `POST /network` |
| Müşteri listesi | `GET /customers` |
| Müşteri oluştur | `POST /customers` |
| Müşteriyi sil | `DELETE /customers/{username}` |
| Etkin/devre dışı | `POST /customers/{username}/status` |
| Süre | `POST /customers/{username}/expiry` |
| Cihaz limiti (1–10) | `POST /customers/{username}/limit` |
| VPN parolası | `POST /customers/{username}/password` |

Müşteri oluştururken JSON gövdesinde `username`, `password`, `days` ve `max_same_clients` alanlarını gönderin. Her hesap için benzersiz bir parola belirleyin. Yanıttaki `profile_url` kişiye özeldir.

Bayiyi yönetici notuna eklemek için Seller sunucusu, oturumunda doğruladığı bayi bilgilerini yalnızca müşteri oluşturma isteğine ekleyebilir. Örnek alan `"dealer": {"name": "Örnek Bayi", "username": "ornek_bayi"}` şeklindedir. Ad tek satırda en fazla 48 yazdırılabilir karakter, kullanıcı adı 1–32 Latin harfi (A–Z, a–z), rakam, alt çizgi veya kısa çizgi içerebilir. Her iki alan zorunludur. Bayi parolası veya başka alan göndermeyin. Bayi bilgisi yoksa `dealer` alanını tamamen çıkarın.

Panel API anahtarını ve alan biçimini denetler. Bayi oturumunun doğruluğundan Seller sunucusu sorumludur. Panel, müşteri kaydına yalnızca yöneticinin görebildiği `Oluşturan bayi — Örnek Bayi (ornek_bayi) · 28.12.2026 17.18 UTC` biçiminde, sunucunun oluşturma zamanını taşıyan düzenlenebilir bir not ekler. Bu bilgi yetki vermez. Süre uzatmak veya diğer müşteri ayarlarını değiştirmek notu yenilemez. Not, bayi API’sinde ve müşteri profilinde gösterilmez.

**v1.8.96 geçişi** · Silme işlemi için müşteri oluşturma yanıtındaki `profile_token` değerini gizli tutun. `DELETE /api/v1/customers/{username}` çağrısında JSON gövdesi olarak `{"expected_profile":"<oluşturma sırasında saklanan değer>"}` gönderin. Kimlik eksikse 428, hesap değişmişse 409 döner. Başarısız bir silme işinde yeni hesabın kimliğini otomatik olarak alıp yeniden denemeyin.

Ortak anahtarla müşteri işlemleri ve ağ ayarlarını okuma desteklenir. `POST /api/v1/network` için ayrı anahtar gerekir. Panel servisinin `PANEL_API_POLICY` ortam değişkeninde entegrasyon adına göre `sha256` ve `scopes` alanlarını içeren bir JSON nesnesi tanımlayın. Örneğin `{"network_editor":{"sha256":"<64 küçük onaltılık karakter>","scopes":["network.write"]}}`. Özeti en az 32 karakterlik bağımsız, rastgele bir anahtardan hesaplayın. Anahtarın kendisini ayara yazmayın. Hatalı yetki tanımı API erişimini durdurur.

Müşteri eklerken veya süreyi güncellerken gün sayısı yerine `expires_at` alanında Unix zaman damgası gönderebilirsiniz. `days: null` veya `expires_at: null` süresiz erişim verir.

## Terminal menüsü

`sudo any` seçenekleri panel/VPN durumunu gösterir; primary/backup VPN uçlarını ve sabit abonelik URL'sini ayarlar; panel kullanıcı adı/şifresi ile web portunu değiştirir; bayi erişim ayarlarını yönetir. Kaldırma seçeneği ayrıca `DELETE ANYCONNECT PANEL` yazılı onayı ister ve bu VPS'teki paneli, `ocserv` yapılandırmasını ve VPN hesap verilerini siler.

## Profil ve oturum limiti

Kurulum sayfasındaki düğmelerle Cisco Secure Client’ı aç. Uygulama izin isterse içe aktarmayı onayla. Düğmeler çalışmazsa uygulamadaki **Dış Denetim → Sor** ayarını kullan veya sayfanın altında görünen XML linkini **Profile Management → Import Profile → Network Location (URI)** yoluyla ekle. XML, VPN sunucularını listeler. Kullanıcı adı ve VPN şifresi bağlantı sırasında girilir.

1–10 eşzamanlı oturum sınırı müşteri başına her sunucuda anlık uygulanır. Sunucular arası denetim güncel ve ayırt edilebilir oturumlarla periyodik çalışır. Hesabın sona ermesi, durdurulması veya silinmesi ilgili kullanıcının VPN erişimini iptal eder. Bayi API’sinde kullanılan veya önceden paylaşılmış kişisel profil linkleri de hesap etkin olduğu sürece çalışır.

## Güvenlik

Web servisi ayrı, yetkileri sınırlı kullanıcıyla çalışır; root işlemleri sabit izinli helper üzerinden yapılır. Bayi erişim anahtarı kısıtlı dosya izinleriyle korunur. Paneli yalnızca güvendiğin yöneticiler ve bayi sistemleriyle kullan. Mümkünse 8443/TCP'yi sağlayıcı güvenlik duvarında yönetici IP'lerine sınırla.

## Yerel veri yedekleri ve geri dönüş kopyaları

**Ayarlar → Panel güncellemesi → Disk ve sürüm yedekleri** bölümünde ana disk, müşteri verileri, yedek dizini ve geçici alan ayrı gösterilir. Aynı disk birden çok satırda görünebilir. Boş alanları toplamayın. Geçici alan uyarısı varsa yalnızca ana diskte yer açmak yeterli olmayabilir.

- Telegram yedekleme ayarlarında bir yedek parolası tanımlayın ve sunucu dışında saklayın. Zamanlama kapalıyken de doğrulanmış anahtar, güncelleme ve normal geri yükleme öncesi alınan yeni yerel veri kopyalarını şifreler. Bu işlem Telegram’a dosya göndermez. Eski bir `.ugbackup` dosyasını başka bir sunucuda açmak için oluşturulduğu tarihteki parola gerekir.
- **İlk geçişte** v1.8.96 veya daha eski bir panelin güncelleme düğmesi kendi güncelleyicisini kullanır ve ZIP isteyebilir. Bu ilk kopyayı da şifrelemek için yedek anahtarını doğrulayıp yeni sürümün doğrulanmış kurucusunu `--panel` seçeneğiyle çalıştırın. Eski ZIP dosyaları dönüştürülmez.
- Anahtar yoksa veya doğrulanamıyorsa kurtarma için yalnızca sunucu yöneticisine açık bir ZIP oluşturulur. Geçerli anahtarla şifreleme başarısız olursa işlem durur. Bozuk veriler için alınan `.quarantine` dosyası ayrı bir şifresiz kurtarma kopyasıdır. Panelden geri yüklenemez. `/var/lib/ocserv-panel/backups/` dizinine erişimi sınırlayın.
- ZIP ve şifreli veri yedekleri ayrı ayrı saklanır. Her biçim için en son 30 kopya tutulur. Yeni güvenlik kopyaları son düzenli şifreli yedeği silmez. Yazılım kopyalarının otomatik temizliği başlangıçta kapalıdır. 3, 5, 10, 20 veya 30 seçildiğinde temizlik bir sonraki başarılı güncellemeden itibaren uygulanır. Doğrulanmış geri dönüş kopyası ve eski biçimli yazılım arşivleri korunur.

## Geliştirme

```bash
python3 -m pip install Flask==3.1.3 cryptography pytest playwright
python3 -m playwright install chromium
python3 -m pytest -q -rs
python3 -m py_compile app.py helper/ocserv-panel-helper
for script in install.sh scripts/*.sh scripts/ocserv-nat tests/check-*.sh; do bash -n "$script" || exit; done
node --check static/app.js
```

