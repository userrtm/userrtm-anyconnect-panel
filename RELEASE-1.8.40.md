# UserrTM AnyConnect Panel v1.8.40

**YouTube yönlendirmesi ilk kurulumda ve güncelleme sonrasında kapalıdır.** Panelin güncellenmesi mevcut VPN girişlerini, hesapları ya da X-UI kurulumunu değiştirmez. Ek hizmetleri kurana kadar WireGuard ayarları oluşturulmaz.

## Tiran çıkışını kurma

1. Önce şifreli panel yedeğinizi ve VPS yedeğini doğrulayın. v1.8.39 üzerinde **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu kullanın. Panel yeniden açıldığında sürümü kontrol edin.
2. **Menü → YouTube yönlendirmesi → Çıkış ekle** bölümüne çıkış adı, Tiran VPS’inin genel IPv4 adresi ve boş bir UDP portu girin. Önerilen port 51986. Sağlayıcı güvenlik duvarında bu porta yalnız seçtiğiniz VPN sunucularının genel IPv4 adreslerinden izin verin. Tiran için yeni AnyConnect node’u, domain veya müşteri hesabı gerekmez.
3. Çıkış kartından **Kurulum komutu** ile oluşturulan komutu Tiran'daki Ubuntu 24.04 VPS’inde çalıştırın. Komuttaki HTTPS adresinin size ait panele ait olduğunu doğrulayın. Terminal istediğinde ayrı gösterilen 15 dakikalık, tek kullanımlık kayıt kodunu yapıştırın. Kodu komuta eklemeyin veya paylaşmayın. Özel WireGuard anahtarı yalnız ilgili VPS’te saklanır.
4. Aynı sayfada kaynak olarak **Ana sunucu** veya yönetilen VPN sunucularını seçin. Her birinin Tiran’a ulaşan genel IPv4 adresini girin. Müşterinin AnyConnect oturumunu sonlandıran ve occtl ile gören sunucuyu kullanın. Sadece 443 trafiğini yönlendiren giriş VPS’ine kurmayın. Bir kaynak aynı anda bir çıkışa ait olabilir.
5. Kendi **tek test hesabınızı** seçip **Seçimi kaydet** düğmesini kullanın. Her seçtiğiniz kaynak için kendi kurulum komutunu o makinede çalıştırın. Her sunucu ayrı kayıt kodu kullanır. Kaynak ve çıkış aynı makineye kurulamaz. Birden fazla Almanya kaynağı aynı Tiran çıkışını paylaşabilir.
6. Eşleştirmeler tamamlanınca **Yönlendirmeyi aç** düğmesine basın. Müşterinin hostu ve profili değişmez. Durumu ve sayaçları takip edin. İlk testten sonra yalnız açıkça seçilen hesaplar eklenebilir. Çoklu etkinleştirmede panel gerçek cihaz testinin yapıldığına dair yönetici onayı ister. Toplu varsayılan etkinleştirme yoktur.

## Çalışma sınırları ve test

- Kaynakta yalnız seçilen hesapların etkin VPN arayüzü ve sanal IPv4 adresi birlikte eşleştiğinde kural uygulanır. Normal DNS isteklerinden belirlenen YouTube, Shorts, Music ve video dağıtım hedefleri için TCP 80/443 ile UDP 443 tünele alınır. Akıllı DNS açıksa sorgular mevcut yönlendiriciye iletilir. Özel DNS, DoH, önbellekteki yanıtlar ve IPv6 hedefleri mevcut çıkıştan gidebilir. Bu sürüm IPv6 yönlendirmesini değiştirmez. Ortak bir adres başka bir alan adına da çözülürse sonraki bağlantılarda normal rota tercih edilir. Bu yöntem yüzde yüz uygulama ayrımı veya reklamsız izleme garantisi vermez.
- Testte telefonu standart VPN DNS ile kullanın. YouTube’u kapatıp açın. Wi-Fi ve mobil bağlantıda ayrı ayrı video, Shorts ve Music deneyin. Video aktarımında **kaynak** trafik sayacının arttığını kontrol edin. Eşzamanlı Telegram, WhatsApp, Instagram, oyun ve başka Google servisleriyle karşılaştırın. Sıradan bir IP kontrolü sadece o tarayıcı isteğinin çıkışını gösterir. İkinci, seçilmemiş hesapta normal çıkış korunmalı.
- Çıkışta geçici olarak yalnız `sudo systemctl stop userrtm-youtube.service` çalıştırın. Kaynakta Almanya’ya geri dönüşü ve yeni video bağlantılarını kontrol edin. `sudo systemctl start userrtm-youtube.service` ile yeniden başlatın. Tünel ping ve YouTube HTTPS kontrolü düzeldiğinde yeni bağlantılar yeniden seçilir. Açık video veya QUIC oturumu yeniden bağlanabilir. İki makinede ayrı ayrı planlı yeniden başlatma deneyin. Panel uzun süre erişilemezse yetki süresi dolar ve ek kurallar kaldırılır.
- Günlük ve aylık toplamlar UTC kullanır. Kesintiden hemen önceki son örnek kaybolabilir. Kaynaktaki sayaçlar seçili müşteri trafiğini ölçer. Çıkış toplamı aynı paketleri ve sağlık kontrollerini de içerir. İki tarafı toplamayın. Hızlar örnekleme aralığının ortalamasıdır.
- Ubuntu 24.04, systemd, IPv4, kernel WireGuard, nftables ve kaynakta nftset destekli dnsmasq-base gerekir. Ayrılmış ağ 10.244.231.0/24, yönlendirme tablosu 41986, kural öncelikleri 108 ve 109, kaynak DNS dinleyicileri 30680’den başlar. Çakışmalarda eski tünelleri silmeyin. Aynı deneme için daha önce başlattığınız geçici yönlendirmeyi kapatın.

## Durdurma, güncelleme ve geri alma

Önce panelde yönlendirmeyi kapatıp kaynağın kapalı durumu bildirmesini bekleyin. Sunucu veya müşteri seçimini kapalıyken düzenleyin. Çıkışı silmek panel yetkisini kaldırır. Bir makinedeki hizmeti kalıcı kaldırmak için paneldeki kaldırma komutunu yalnız o makinede çalıştırın. Yerel sayaçlar ve özel anahtar da silinir. Sağlayıcıya eklediğiniz UDP iznini gerekiyorsa kaldırın.

Hizmet adı `userrtm-youtube.service`. Teşhis için `sudo systemctl status userrtm-youtube.service` ve `sudo journalctl -u userrtm-youtube.service -n 40 --no-pager` kullanılabilir. Normal yeniden başlatmada hizmet kendi ayarlarını alır. Kurulum başarısız olursa betik önceki yönetilen dosyaları ve hizmet durumunu geri yüklemeye çalışır. İndirilen Ubuntu paketleri sistemde kalabilir.

Yedekten dönüşte sunucu adresleri korunur. Yönlendirme kapalı kalır, kullanıcı seçimi ve eski eşleştirme yetkileri sıfırlanır. Yeni komut ve kodlarla eşleştirin. Özel anahtarlar, canlı ölçümler ve makine sayaçları panel yedeğinde yer almaz. Panel sürümünü geri almadan önce yönlendirmeyi kapatın. Panel güncellemesi ayrı makinelerdeki ajan kodunu kendiliğinden güncellemez.
