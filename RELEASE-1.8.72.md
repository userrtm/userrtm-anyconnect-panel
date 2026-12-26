# iPhone bağlantısı ve OpenConnect kurulumu

## OpenConnect

Kurulum ekranındaki **Tüm tünelleri indir** düğmesi, yanındaki sayı ve XML açıklaması dört dilde kaldırıldı. Ana sunucu ve her yedek sunucu için **Profil ekle** kullanılabilir. **Seç** ile farklı bir adresi ilk sıraya alabilirsiniz. Mevcut profil bağlantıları ve Cisco’nun toplu içe aktarma özelliği korunur.

## iPhone kilitliyken veri akışı

Bazen iPhone VPN’e bağlı görünürken bildirimler ve internet trafiği durabiliyor. Telefon hâlâ veri gönderdiği için yalnızca sunucuya gelen paketlere bakmak, telefona giden yolun çalıştığını göstermiyor.

Yeni **1.6.1-mobile-recovery** derlemesi, iOS bildiren oturumlarda telefona gönderilecek veri olduğunda DTLS üzerinden en sık üç saniyede bir yanıt ister. Son başarılı DTLS el sıkışması veya doğrulanmış yoklama yanıtı üzerinden yedi saniye geçmişse sonraki veriyi mevcut TLS bağlantısına yönlendirir. Uzun beklemenin ardından ilk pakette de bu kontrol yapılır. Telefonun yalnızca veri göndermesi UDP’ye dönüş için yeterli sayılmaz. Yeni bir DTLS oturumu kurulduğunda veya telefondan DTLS yoklamasına yanıt geldiğinde UDP yeniden kullanılabilir.

- Denetim panelin 25 saniyelik standart geçiş ayarıyla ve 90 veya 300 saniyelik DPD değerleriyle çalışır. Önceki mobil sürümün kısa sessizlik denetimi korunur. Ek yoklama için boşta çalışan bir zamanlayıcı yoktur.
- Telefonun ağı veya TLS bağlantısı da kesilirse bu yöntem veri teslimini sağlayamaz. İlk kayıp sırasında bazı paketler ulaşmayabilir. Yoklamalar ek trafik oluşturur. DTLS yanıtı vermeyen istemciler daha uzun süre TCP kullanabilir.
- Panel güncellemesi VPN hizmetini yeniden başlatmaz, sunucu derlemesini seçmez ve müşteri ayarlarını değiştirmez.

## Dört girişli sunucular için ek bakım aracı

Bu daldaki geçiş aracı v1.8.72 panelinde dört veya daha fazla yerel girişi destekler. Panel kayıtlarıyla WireGuard eşleri ve her eşin tekil /32 adresi tam olarak eşleşmelidir. Eksik ya da fazladan bir eş varsa işlem durur.

Onaylı `1.6.1-sleep` üzerinde önce `sudo python3 -I scripts/ocserv-transition.py --mobile check` kullanın. Bu kontrol VPN'i yeniden başlatmaz ve çalışan yapılandırmayı değiştirmez. Araç etkin girişlerin sertifikalarını denetler. Panelin yönettiği eski girişler varsa bunları geçici bir kopyadan çıkarır ve kopyayı hem çalışan hem de hedef derlemeyle sınar. Beklenmeyen satırlar veya çakışan girişler varsa elle silmeden önce kaynağını inceleyin.

Yalnızca ayrı bir bakım sırasında yapılan geçişte araç özgün dosyayı özel yedeğe alır. Eski girişleri ancak hizmet durduktan sonra çıkarır. Önceki derlemeye geri dönüldüğünde de bu girişler kapalı kalır. Mobil kurtarma aşamasına geçmek için önce `1.6.1-mobile` onaylanmalıdır. Deneme ve geri dönüş hizmeti yeniden başlatır. Kesintisiz kullanım gerekiyorsa ön denetimde durun.

## Sunucuda deneme ve geri dönüş

Önce ayrı bir test ortamı kullanın. v1.8.72 paneli ile önceden onaylanmış [1.6.1-mobile](RELEASE-1.8.68.md) kurulumu gerekir. Sürüm dizininden aşağıdaki adımları uygulayın.

1. `sudo bash scripts/prepare-ocserv-161.sh --mobile-recovery` ile ayrı dizine derleyin. Aynı komutun sonuna `--verify` ekleyerek doğrulayın.
2. `sudo python3 -I scripts/ocserv-transition.py --mobile-recovery check` ile ön denetimi çalıştırın.
3. Bakım sırasında bağlı kullanıcı kalmadığında aynı komutta `check` yerine `trial` kullanın. Araç yerel yedeği doğrular, geri dönüş zamanlayıcısını başlatır ve VPN hizmetini yeni derlemeyle açar.
4. Bağlantıyı ve çift yönlü veri akışını kontrol edin. Başlangıçtan itibaren **10 dakika içinde** `confirm` ile onaylayın veya otomatik geri dönüşü bekleyin. Deneme sırasında ayar değiştirmeyin veya sunucuyu yeniden başlatmayın. Durum için `status`, önceki mobil derlemeye dönmek için oturumsuz bakımda `rollback` kullanın.

## Doğrulama kapsamı

Beş yalıtılmış girişte Linux OpenConnect istemcileri iOS kimliği bildirir. Test, istemciden sunucuya veri giderken yalnızca telefona giden dış UDP paketlerini 14 saniye durdurur. Aynı oturumda 10 saniyeden önce TLS ile veri alımı, son dört saniyedeki verinin bütünlüğü ve engel kalkınca DTLS’ye dönüş denetlenir. Ayrı bir uzun bekleme testi aynı TLS oturumundan 955 saniye sonra veri alınmasını sınar.

Bu testler Apple bildirimlerinin gerçek cihazda teslimini ölçmez. Uzun kilit denemesini ayrı ortamda, Wi-Fi ve hücresel ağda tekrarlayın. Ekran kilitliyken 15. ve 20. dakikada bildirim teslimini ve ekran açıldığında internet erişimini kontrol edin.
