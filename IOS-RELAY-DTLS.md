# iOS tünellerinde geciken DTLS yanıtları

Bu dal, ocserv 1.6.1 mobile-recovery için bağımsız bir derleme ve karşılaştırma deneyi içerir. v1.8.83 ana sunucu paketinin kurulumu ve geri alma adımları [sürüm notlarında](RELEASE-1.8.83.md) yer alır. Panel yükseltmesi tek başına yeni worker’ı etkinleştirmez.

## Ne değişiyor?

Doğrudan bağlantıda VPN oturumu node üzerinde sonlanır. Tünel girişinde ise `scripts/tunnel-agent.py` dış TCP ve UDP trafiğini WireGuard üzerinden `scripts/tunnel-hub.py` tarafından yönetilen merkeze aktarır. İki yolda da aynı iOS zamanlama kuralı çalışabilir.

Sürekli indirme sırasında mevcut worker yaklaşık 3. ve 6. saniyelerde DTLS bağlantısını yoklar. Son onaydan 7 saniye sonra yanıt yoksa TCP'ye geçer. İlk yanıt kaybolursa ikincisine yaklaşık bir saniye kalır. İndirme çalışsa bile geç bir yanıt yavaş TCP yoluna geçişe neden olabilir.

Yeni worker yalnızca mevcut iOS kurtarma ayarı etkinse, yerel adres `10.78.0.1` ve karşı uç `10.78.0.2–254` aralığındaysa ek yoklama yapar. Etkin DTLS indirmesinde yanıt beklenirken en az bir tam saniye sonra bir kez daha dener. Sıradaki düzenli yoklamaya 750 ms veya daha az kalmışsa bu denemeyi atlar. Düzenli yoklamaları ve 7 saniyelik eşiği ötelemez. Yükleme trafiği tek başına onay sayılmaz. Boştayken ek trafik üretmez.

## Ayrı ortamda ölçülen sonuçlar

Ağ kartı olmayan QEMU misafirlerinde Linux OpenConnect 9.12, `--os=apple-ios` ile gerçek DTLS oturumu açtı. Tünelde projenin nftables kuralları ve WireGuard kullanıldı. Doğrudan bağlantı aynı sunucuda ayrı bir ağ yoluyla modellendi. Gerçek telefon, uygulama ve canlı sunucu bu deneyde yer almadı. Geçmişte gözlenen gecikme aralığı yük seçimine yön verdi. Kontrol paketlerinin kaybı ve gecikmesi deneysel varsayımlardır.

Her hücre bir 12 saniyelik akışta **ardışık veriler arasındaki en uzun süreyi** gösterir. Üçüncü ölçüm tam özellikli derlemeyle ayrı bir tekrardır.

| Koşul | Mevcut worker | Yeni worker | Yeni worker, tam derleme |
| --- | ---: | ---: | ---: |
| Geciken yükleme, 480 UDP paketi | 2.257,3 ms | 69,5 ms | 60,7 ms |
| Yavaş dış TCP, 60 sıralı TCP parçası | 2.187,1 ms | 292,1 ms | 228,5 ms |

İki koşulda da bütün veriler ulaştı. İlkinde 200 ms'den fazla geciken paket sayısı 90'dan sıfıra düştü. İkincisinde 500 ms'yi aşan tek boşluk ortadan kalktı. Bu süreler uygulamanın oynatma veya tamponlama süresini ölçmez.

- Normal doğrudan ve tünelli akışların her birinde 480 paketin tamamı ulaştı. Aynı yapay kontrol kaybı doğrudan yola uygulandığında TCP geçişi sürdü. Bulgular WireGuard'ın tek başına neden olduğunu göstermiyor.
- İki kısa yanıt kaybında yeni tünel oturumu DTLS'de kaldı. İstemciye giden tüm UDP kesildiğinde veri eski sürümde 5,94 saniye, yeni sürümde 5,76 saniye sonra TCP ile geri geldi. Sırasıyla 246 ve 253 paket ulaştı. Kesinti sırasında kayıp oldu. Son iki saniyedeki verilerin tamamı ulaştı ve VPN yeniden bağlanmadı.
- v1.8.80 (`ae21aa4`) ve v1.8.81 adayı (`3e303c1`) üzerinde ayrı ayrı 442 test ve 3 alt test geçti. C testleri saniye sınırındaki 1.000 başlangıç anını, kapsam dışı oturumları, geç yanıtları ve gerçek kesinti eşiğini de denetler.

Aynı deneyde ana sunucunun derleme yollarını kullanan sürüm tekrar sınandı. Geciken yüklemede en uzun aralık 2.217,1 ms'den 61,9 ms'ye, yavaş dış TCP'de 2.318,9 ms'den 220,0 ms'ye indi. Ayrı bir QEMU denemesinde salt okunur dosya bağlama ve geri alma sırasında açık DTLS oturumunun işlem kimliği değişmedi. İki aşamada toplam 240 paketin tamamı ulaştı. Yeni TLS bağlantılarında her aşamaya karşılık gelen worker dosyası doğrulandı.

## Geliştirici için tekrar üretim

Derleme normal kullanıcı hesabıyla boş bir çıktı yolunda çalışır. Gerekli paketleri `bash scripts/prepare-ocserv-161.sh --dependencies` listeler. Arşiv, hazırlama betiği ve worker kaynağı beklenen SHA-256 değerleriyle eşleşmelidir.

```sh
python3 -I scripts/build-ios-relay.py ocserv-1.6.1.tar.xz ./build-relay
python3 -I scripts/build-ios-relay.py ocserv-1.6.1.tar.xz ./lab-old --baseline --lab
python3 -I scripts/build-ios-relay.py ocserv-1.6.1.tar.xz ./lab-new --lab
python3 -m pytest -q tests/test_ios_relay_worker.py
```

`--prepare-only` Meson öncesinde durur. Tam derleme ayrı bir `1.6.1-mobile-relay` öneki kullanır. Betik kurulum yapmaz. Ubuntu 24.04 ve 26.04 paketlerinde `--hub-worker` mevcut yardımcı dosya yollarını korur. Asıl motorun dosyaları değiştirilmez. Yalnızca yeni bağlantılar yeni worker ile açılır.

Ağ deneyi yalnızca tek kullanımlık, harici disksiz, `-nic none` ile açılmış QEMU initramfs içinde çalıştırılmalıdır. Deney misafirdeki worker dosyasını değiştirir. Kullanılan ortam Linux 6.12, Python 3.13, iproute2, nftables, WireGuard, OpenSSL, ping, OpenConnect ve ocserv araçlarını içerir. TUN, veth, ağ ad alanları, NAT, netem, prio ve u32 desteği gerekir.

1. Misafire temel ocserv, occtl, ocpasswd ve kütüphanelerini ekleyin. Temel worker yolu `/usr/sbin/ocserv-worker`, karşılaştırılacak yeni dosya `/opt/ios-fixed-worker` olmalı. Çıktılar ilgili derlemede `build/src` altındadır.
2. `tests/ios_lab_vpn.py`, `tests/ios_relay_lab.py`, `scripts/tunnel-agent.py` ve `scripts/tunnel-hub.py` dosyalarını misafirde `/work` altına kopyalayın. `/work/case.txt` içine örneğin `new tunnel uplink` yazın. Her açılışta tek koşul seçin. İlk alan `old` veya `new`, ikinci alan `direct` veya `tunnel`, üçüncü alan `normal`, `late`, `double`, `uplink`, `queue` veya `outage` olabilir.
3. Misafirde PID 1 olarak çalışan `/init` kabuğu proc, sysfs ve devtmpfs bağlandıktan sonra `/work` içinde `sh ./_entrypoint` çalıştırır. Bu dosyanın içeriği `exec /usr/bin/python3 -I -B -u ./ios_relay_lab.py` olmalı. Her karşılaştırmada temiz bir misafir kullanın.

Erişim gecikmesi yön başına 75 ms, WireGuard ek gecikmesi yön başına 3 ms, TUN MTU 1254 ve WireGuard MTU 1420 olarak ayarlandı. İki ana senaryoda ilk 56–79 baytlık UDP yanıtı düşürüldü. `uplink` yükleme yönünü 2.359 ms'ye çıkardı. `queue` yalnız kısa UDP yanıtlarını bu kadar geciktirdi ve dış TCP indirme gecikmesini 1.960 ms yaptı. UDP akışı saniyede 40 adet 1.200 baytlık paket, TCP akışı saniyede 5 adet 4.400 baytlık parça gönderdi.
