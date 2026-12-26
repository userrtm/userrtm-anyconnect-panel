# v1.8.67 · iPhone ekran kilidi ve OneConnect

Bu sürümdeki isteğe bağlı `1.6.1-sleep` derlemesi, iPhone kilitlendiğinde görülen kopmalar için [ocserv #808 değişikliğini](https://gitlab.com/openconnect/ocserv/-/commit/113d1e1fdb8ea61d8dcd7c64db50f89d7069d002) ve v1.8.66’daki OneConnect parola düzeltmesini birlikte içerir.

- ocserv, bağlantı kurulurken `X-CSTP-TCP-Keepalive` değerini `false` olarak bildirir. Normal CSTP keepalive, mobil DPD, TCP ve DTLS ayarları korunur. İstemcide “Only use TCP” seçeneğini açmak gerekmez.
- Desteklenen Clavister OneConnect istemcileri düz parola doğrulamasında önce kullanıcı adı, ardından parola formu alır. Cisco’nun giriş akışı, parola denetimi, oturum çerezi ve cihaz sınırları korunur.
- **Panel güncellemesi yeni VPN derlemesini etkinleştirmez.** Önceki derlemeler ayrı dizinlerde tutulur. Yeni seçenek, çalışan VPN’e geçiş için ayrıca planlanmış bir bakım gerektirir.

## Deneme ve geri dönüş

Önce ayrı bir test ortamı kullanın. Ana panel v1.8.67, derleme bağımlılıkları, yöneticiye ait korumalı sürüm dosyaları ve panelin geçiş aracıyla onaylanmış standart 1.6.1 veya 1.6.1-oneconnect gerekir. Bekleyen bir geçiş varken yeni deneme başlatmayın. Komutlar v1.8.67 kaynak arşivinin kök dizininden çalıştırılır.

1. `sudo bash scripts/prepare-ocserv-161.sh --sleep` ayrı bir derleme hazırlar. `sudo bash scripts/prepare-ocserv-161.sh --sleep --verify` dosyaları ve iki düzeltmeyi denetler.
2. `sudo python3 -I scripts/ocserv-transition.py --sleep check` önceki kurulumu, giriş sertifikalarını ve sunucu yapılandırmasını doğrular.
3. Bakım sırasında oturum kalmadığında aynı komutta `check` yerine `trial` kullanılır. Araç yerel yedek alır, geri dönüş zamanlayıcısını kurar ve hizmeti yeniden başlatır. Deneme boyunca sunucuyu yeniden başlatmayın ve yapılandırmayı değiştirmeyin.
4. `--sleep status` ile durumu izleyin. Kısa giriş, veri ve yeniden bağlantı kontrolleri başarılıysa başlangıçtan itibaren **10 dakika içinde** `--sleep confirm` ile onaylayın. Onay gelmezse zamanlayıcı önceki derlemeye dönmeyi dener. `--sleep rollback` elle geri dönüş sağlar. Onaylı bir derlemeden geri dönüş için oturumsuz bakım gerekir. Her işlemde aynı sürümün geçiş aracını kullanın.

## Doğrulama kapsamı

GitHub Actions geçici makinelerde beş ayrı WireGuard girişi ve dört sunucu derlemesini sınar. Sentetik iOS istemcileri kullanıcı adı, parola, çerez ve CSTP başlıklarını denetler. Uzun testte on bağlantıda uygulama trafiği olmadan 15 dakika 35 saniye boyunca aynı TLS oturumu üzerinden dört DPD yanıtı beklenir. Linux OpenConnect ile TCP, DTLS, çift yönlü trafik, yeniden bağlantı ve 100 eşzamanlı oturum ayrıca sınanır.

Sentetik istemci iOS’un uyku zamanlamasını ve bildirim teslimini taklit etmez. Gerçek cihazda uzun kilit testini, 10 dakikalık geri dönüş süresini aşacağı için önce ayrı bir doğrulama ortamında yapın. Wi-Fi ve hücresel ağda Cisco ve OneConnect’i sırayla deneyin. Kilitliyken 5., 10. ve 15. dakikalarda mesaj ve arama teslimini, ekran açılınca bağlantının durumunu kontrol edin. Bu sürüm belirli bir uygulamada video performansı veya bildirim teslimi garantisi vermez.
