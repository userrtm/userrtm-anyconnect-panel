# v1.8.68 · Kilitli iPhone ve video aktarımı

`1.6.1-mobile`, OneConnect’in iki aşamalı girişini ve ocserv #808 değişikliğini korur. Panelin güncellenmesi çalışan VPN’i değiştirmez.

## Neler değişti?

- Sunucu, iOS bildiren istemcilerle platform bilgisi eksik olan Clavister OneConnect bağlantılarını kapsar. İstemci adı yalnızca taşıma davranışını seçer. Parola denetimi ve cihaz sınırı aynı kalır.
- Panelin 90 ve 300 saniyelik DPD ayarlarında, sunucu kontrol kanalından 60 saniye haber almazsa ilk periyodik kontrolde yoklama gönderir. Yoklamalar en az 60 saniye aralıklıdır. İstemciye bildirilen değerler değişmez. Son gerçek kontrol mesajının üzerinden 60 dakika geçince ilk uygun kontrolde yanıtsız oturum kapatılır. Soket hatası, açıkça kapatılan bağlantı ve yapılandırılmış oturum sınırları daha önce sonlandırabilir. Yanıtsız oturum bir cihaz yuvasını daha uzun tutabilir. Ek yoklamalar pil tüketimini artırabilir.
- Varsayılan 25 saniyelik UDP bekleme süresi bu istemcilerde 4 saniyeye iner. Sunucu bu süreyi aşan sessizlikten sonra ilk veri gönderiminde mevcut TLS kanalını kullanır. DTLS paketleri yeniden ulaştığında UDP kullanılabilir. Özel süreler ve yalnız TCP seçimi korunur. Bu değişiklik, UDP aktarımının durduğu videolardaki beklemeyi hedefler.

## Laboratuvar

Beş yalıtılmış WireGuard girişinde iki istemci biçimiyle on oturum açılır. Uzun PR testinde istemci 955 saniye boyunca VPN verisi veya DPD yanıtı göndermez. İlk 320 saniyede o bağlantının TCP onayları da düşürülür. Ardından işletim sistemi TCP onayı verebilir. Uyanışta aynı TLS bağlantısında hem yeni yoklama yanıtı hem tünel içinden ICMP dönüşü gerekir. Ana dalda kısa test uygulanır.

Ayrı video testinde beş Linux OpenConnect istemcisiyle dış UDP engellenir. Aynı oturumda sekiz saniyeden önce ilk verinin gelişi, üç veri grubunun bütünlüğü ve engel kalkınca DTLS’ye dönüş denetlenir. Gerçek iPhone uyku zamanlaması, Apple bildirimleri ve TikTok ağı bu testlere dahil değildir. Ağ tamamen kapalıyken sunucu telefona bildirim ulaştıramaz.

## Ayrı bakım ve geri dönüş

Önce yalıtılmış ortamda doğrulayın. v1.8.68 paneli ve onaylı `1.6.1-sleep` gerekir. Sürüm arşivinin kök dizininde `sudo bash scripts/prepare-ocserv-161.sh --mobile` ve ardından aynı komutun `--verify` seçeneğiyle derlemeyi hazırlayıp doğrulayın.

`sudo python3 -I scripts/ocserv-transition.py --mobile check` ön denetimi çalıştırır. Bağlı kullanıcı kalmadığında bakım için son sözcüğü `trial` yapın. Araç yerel yedeği doğrular ve 10 dakikalık geri dönüş zamanlayıcısını kurar. Hızlı bağlantı ve veri kontrollerinden sonra süre dolmadan `confirm` ile onaylayın veya otomatik geri dönüşü bekleyin. Deneme sırasında ayar değiştirmeyin ve sunucuyu yeniden başlatmayın. Durum için `status`, onaydan sonra oturumsuz bakımda geri dönüş için `rollback` kullanın. Uzun kilit testi deneme süresinden uzundur.
