# iPhone tünelinde geçici aktarım denemesi

Bu araç ana panel sunucusundaki tek bir iPhone oturumuna giden ani veri yığınlarını Linux FQ ile zamana yayar. Uygulama içeriğini okumaz. Deneme boyunca o oturumdaki **tüm uygulamaların her indirme akışı** varsayılan olarak en fazla 8 Mbit/sn hızla gönderilir. Birden fazla akışın toplamı bu değeri aşabilir. Yavaşlamanın başka nedenleri varsa bu sınır videoyu iyileştirmeyebilir veya yavaşlatabilir.

## Kullanım

Panel güncellemesi bittikten sonra iPhone ile tek bir otomatik WireGuard girişine bağlanın. Aynı ağda kalın. Komutu ana panel VPS’inde çalıştırın. Örnek hesap adını değiştirin.

```bash
sudo /usr/bin/python3 -I scripts/ios-tunnel-pacing.py TEST_HESABI --trial
```

- `--trial` olmadan yalnız ön kontrol çalışır. Ana panelin yüklü oturum denetimleri, Python 3, systemd, iproute2 ve çekirdekte sch_fq desteği gerekir. Node, doğrudan giriş, yalnız TLS, belirsiz veya birden çok yerel oturum ve özel trafik sırası kabul edilmez.
- İlk 15 saniyede mevcut bağlantı ölçülür. **Deneme başladı** yazınca aynı ağda üç dakika boyunca yeni videolar izleyin. İlk görüntünün gelme süresini ve duraklamaları karşılaştırın. Süre sona erince eski ayarda tekrar deneyin. Ctrl+C ile erken bitirebilirsiniz.
- `--seconds` 30–600 saniye, `--mbps` akış başına 4–50 Mbit/sn aralığındadır. Yeni bağlantılara otomatik uygulanmaz. VPN motoru, müşteri yapılandırması, genel MTU, DNS ve güvenlik duvarı değişmez.
- Aktarım sayacı sunucudan telefona giden veri miktarını gösterir. ICMP yanıtları ve gecikme değişimi uygulamadaki görüntü kalitesini doğrulamaz. Oynatma sırasında biriken veriler ve oynatıcının ara belleği hızı değiştirebilir.

## Geri dönüş

Araç önce geçici bir systemd zamanlayıcısı kurar. Kuramazsa denemeyi başlatmaz. Oturumun arayüz numarasına yeni bir FQ sırası ekler. Var olan özel sırayı değiştirmez. Oturum veya izin değiştiğinde, yeni sırada en az üç paket düştüğünde veya kontrolde en az 64 paket beklediğinde deneme durur. Çıkışta eski varsayılan sıra doğrulanır. İşlem beklenmedik biçimde sonlanırsa koruma süresi deneme süresinden yaklaşık 15 saniye sonra dolar. Zamanlayıcı yalnız o arayüz numarası, sıra kimliği ve sıra türü ile eşleşen denemeyi kaldırır. Geri dönüş doğrulanamazsa sadece test telefonundaki VPN oturumunu kapatmak geçici arayüzü kaldırır.

## Doğrulama

`tests/test_ios_tunnel_pacing.py` geçici hesap ve oturumlarla seçim, reddetme, arıza ve geri dönüş kontrollerini sınar. `tests/check_session_pacing.py` yalnız tek kullanımlık Linux test makinesinde ayrı bir ağ ad alanı açar. Gerçek TUN arayüzlerinde yerel ve yönlendirilmiş UDP akışlarını uygulama öncesi, sırası ve sonrasında karşılaştırır. Fiziksel iPhone ve TikTok oynatımı ayrıca doğrulanmalıdır.
