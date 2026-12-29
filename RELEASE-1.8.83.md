# v1.8.83 · iPhone tünel düzeltmesinin kurulumu

v1.8.82’de panelin salt okunur dosya sistemi, iPhone tünel düzeltmesinin kurulumu sırasında 503 hatasına yol açabiliyordu. Kurulum ve geri alma artık kendi geçici systemd hizmetinde çalışır. Hizmet yalnızca motor, geçiş yedeği ve ocserv hizmet ayarları için gereken dizinlere ve iki kilit dosyasına yazabilir. Panelin kalıcı izinleri korunur.

## Etkinleştirme

1. Ana sunucuda **Ayarlar → Güncelleme ve geri alma** bölümünde paneli v1.8.83’e güncelleyin. Güncelleyici önce müşteri verilerini, yazılımı ve yapılandırmayı yedekler.
2. **iPhone tünel videosu → Düzeltmeyi kur** seçeneğini onaylayın. Kurulum, yayımlanan paketi doğrular ve geçişten önce çalışan motoru ve ayarlarını ayrıca yedekler.
3. **Yenile** ile etkinlik durumunu, yedek numarasını ve çalışan dosyanın özetini kontrol edin. Gerekirse aynı bölümde **Düzeltmeyi geri al** seçeneğini kullanın. Panel sürümünü geri almadan önce motor değişikliğini geri alın.

Geçiş VPN hizmetini yeniden başlatmaz. Açık oturumlar kendi motoruyla devam eder. Ek DTLS yoklaması yalnızca ana sunucuya WireGuard tüneli üzerinden gelen uygun yeni iOS oturumları içindir. Node güncellemesi gerekmez. Desteklenen ana sunucular Ubuntu 24.04 veya 26.04 amd64 ve ocserv 1.6.1 mobile-recovery kullanır.

## Doğrulama

Ubuntu 24.04 ve 26.04 testleri, paneldeki salt okunur dizinler ile yardımcı programın gerçek JSON girişini kullanır. Testler kurulum ve geri alma öncesinde açılan TLS bağlantılarından yanıt alındığını, ana işlemin değişmediğini ve yeni bağlantıların beklenen motorla açıldığını kontrol eder. Bu sürüm iOS paket zamanlamasını değiştirmez. [Önceki laboratuvar çalışması](https://github.com/userrtm/userrtm-anyconnect-panel/blob/v1.8.82/IOS-RELAY-DTLS.md) gerçek bir iPhone’da TikTok oynatma ölçümü içermez.
