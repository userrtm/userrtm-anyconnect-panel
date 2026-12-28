# v1.8.82 · iOS tünellerinde geciken DTLS yanıtları

Tünel üzerinden video izlerken ilk DTLS yoklamasının yanıtı kaybolursa ikinci yanıt için yaklaşık bir saniye kalır. Gecikme yüksekse UDP üzerinden veri akarken bile oturum TCP’ye geçebilir. Yeni `ocserv-worker` sürümü, indirme sürerken en az bir saniye boyunca yanıt alamazsa bir sonraki düzenli yoklamadan önce ek bir yoklama gönderebilir. Yanıt gelmezse mevcut yedi saniyelik TCP’ye geçiş eşiği geçerliliğini korur.

## Kapsam

Bu seçenek **Ubuntu 24.04 ve 26.04 amd64** üzerinde `1.6.1-mobile-recovery` çalıştıran ana VPN sunucusu içindir. Ek yoklama yalnızca WireGuard girişinden gelen, indirme yapan uygun iOS oturumlarında kullanılır. Doğrudan bağlantılar, Android oturumları ve Node sunucuları bu değişikliğin kapsamı dışındadır. Hız sınırı uygulanmaz. DNS, MTU ve müşteri ayarları korunur.

## Etkinleştirme ve geri alma

1. **Ayarlar → Güncelleme ve geri alma** bölümünde paneli v1.8.82’ye güncelleyin. Bu aşamada ek yoklama kapalı kalır.
2. Aynı bölümde iOS tünel seçeneğini açın. Uyumluluk denetimi ve yedekleme tamamlandıktan sonra systemd yeni `ocserv-worker` dosyasını yalnızca ana sunucudaki VPN hizmetine salt okunur olarak bağlar. VPN hizmeti yeniden başlatılmaz. Açık oturumlar önceki sürümle devam eder.
3. Önceki `ocserv-worker` sürümüne dönmek için aynı bölümde iOS tünel değişikliğini geri alın. Geri alma da yeni oturumlar için geçerlidir. Mevcut bağlantıları kapatmanız gerekmez. Paneli önceki bir sürüme döndürmek isterseniz önce bu bölümden motor düzeltmesini geri alın.

## Ayrı ortamda ölçülen etki

Linux OpenConnect, iOS istemci kimliğiyle WireGuard tüneli üzerinden veri aktardı. İlk kısa UDP yanıtının kaybolduğu ve yüklemenin geciktiği deneyde ardışık paketler arasındaki en uzun süre 2.257 ms’den 61 ms’ye düştü. Yavaş TCP senaryosunda en uzun veri aralığı 2.187 ms’den 229 ms’ye indi. İki karşılaştırmada da yeni sürümün tam derlemesi kullanıldı.

Bu süreler ağdaki veri aralıklarını gösterir. Fiziksel iPhone’da TikTok oynatma süresi ölçülmedi. [Deney koşulları, kontrol grupları ve kesinti sonuçları](IOS-RELAY-DTLS.md)
