# v1.8.78 · Kurulum, SSH menüsü ve panel portu

## Kesilen kurulumu sürdürme

- İlk panel kurulumunda paketler, sertifika, yapılandırma, uygulama, servis dosyaları, yönetici kaydı ve servislerin başlatılması ayrı adımlarda izlenir. Bağlantı kesilirse aynı sürümün kurulumunu aynı makinede `--panel` ile tekrar çalıştırın. Tamamlanmış panelin normal güncelleme yolu korunur.
- Kurulum, yalnızca kendi oluşturduğu özel durum dosyasını kullanır. `/var/lib/userrtm-panel-install.state` içinde adım, sürüm ve iki alan adı bulunur. Durum veya mevcut veriler tutarsızsa durur. Eski dosyaları silerek kurulumu zorlamayın.
- Pakete başlamadan önce bağımlılıklar ve bağlantı noktaları denetlenir. HTTP doğrulaması gerekirse 80/TCP ve UFW kontrol edilir. Sağlayıcıdaki erişimi ayrıca doğrulayın. Çalışan bağımsız ocserv kurulumu devralınmaz. Durdurulmuş bir yapılandırmanın dönüşümü açık `MIGRATE` onayı gerektirir.
- Node kurulumunda kaydedilmiş kayıt aynı panel adresiyle kullanılabilir. Paket kurulumu başarısız olursa betiğin koyduğu geçici maskeler temizlenir. Önceden maskelenmiş veya aktif servis varsa kurulum durur. Güç kaybı veya zorla sonlandırmada geçici maskelerin durumunu kontrol edin.

## SSH ile panel yönetimi

`sudo any` menüsündeki 3 ve 4 numaralı işlemler yönetici adını ve parolasını terminalden okur. Başarılı değişiklikler panel oturumlarını geçersiz kılar. Yönetici yeniden giriş yapmalıdır.

### Menü 5 ile iki aşamalı port geçişi

Bu işlemde yalnız panel servisi yeniden başlatılır. Yönetim ekranı kısa süre erişilemez olabilir. Bir SSH oturumunu açık tutun. Eski porta sabitlenmiş kişisel bağlantıların, bayi API adreslerinin ve ara sunucuların geçişini planlayın. Ajan denetimi bunların erişimini ölçmez.

1. Örneğin 8443’ten 9443’e geçerken güvenlik duvarlarını ve dış erişimi hazırlayın. Eski portu açık bırakın. Menü 5’te yeni port ve `BASLAT` ile her iki dinleyiciyi çalıştırın. UFW veya sağlayıcı kuralları otomatik değiştirilmez.
2. Yeni porttan ayrı bir tarayıcıda oturum açın. Ajan kullanan her VPS’e ana paneldeki `/opt/ocserv-panel/update_panel.py` dosyasının doğrulanmış, aynı sürümdeki kopyasını güvenilir SSH aktarımıyla alın. Node için `sudo python3 -I update_panel.py --agent-port node 8443 9443`, tünel girişi için `sudo python3 -I update_panel.py --agent-port gateway 8443 9443` çalıştırın. Yalnız ilgili rolün komutunu kullanın.
3. Adres değişmeden önce iki portta da TLS ve panel yanıtı doğrulanır. Ajanın alan adı, kimlik bilgileri ve varsa sabit panel IP’si korunur. Ters vekil sunucu veya port eşlemesi olan özel kurulumlarda doğrudan doğrulama başarısız olabilir. Bu durumda eski yolu açık tutun.
4. Menü 5’i tekrar açın. Her kayıtlı Node ve tünel girişinin son 65 saniye içinde yeni porttan kimliği doğrulanmış eşitlemesi gelmişse `BITIR` ile tamamlayın. Etkin değişiklik talepleri veya eksik eşitlemeler varsa bekleyin. Gerekirse abonelik adresini `TASI` ile güncelleyin. Ayrı bir hizmet kullanılıyorsa `KORU` ile adresi koruyun. Aboneliğin aynı panele ulaştığı doğrulanır.
5. Geçişi iptal etmek için taşınan ajanlarda portları ters sırada kullanın. Eski porttaki eşitlemeyi bekleyip menüde `GERI` seçin. Sağlık kontrolü başarısız olursa son çalışan servis yapılandırması geri yüklenir. Son durumda dışarıdan paneli ve abonelik bağlantılarını tekrar kontrol edin.

## Node ve güncelleme takibi

- Süresi geçmiş IP ve VPS değişiklik talepleri otomatik yedeğe geçişi, ajan güncellemesini ve uygun motor işlemlerini engellemez. Devam eden talepler korunur.
- Beklenen müşteri listesi iki ardışık ölçümde doğrulanmazsa ayrı bir eşitleme uyarısı gösterilir. Çevrimdışı sunucuların bağlantı durumu ayrı izlenir.
- Sürüm geri alınırken bağlantı koparsa panel beş dakikaya kadar durum sorgusunu yineler. Geri alma komutu ikinci kez gönderilmez.

Bu değişikliklerin iPhone/TikTok oynatımına etkisi veya Ubuntu 26.04’te tam uyumluluk bu aşamada doğrulanmadı.
