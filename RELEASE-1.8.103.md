# v1.8.103 · Android OpenConnect oturum kurtarma

Bir telefon bağlantısını kaybettiğinde sunucu, eski oturumun kapandığını doğrulayana kadar tek cihaz hakkını dolu sayabilir. Bu durum yeni bir girişi geciktirebilir.

## Ne değişir?

- Node ajanı, tek cihaz hakkı olan ve kayıtlı son 30 istemci bilgisi yalnızca Android OpenConnect Java gösteren hesapları denetler. En az bir kaydın son 30 güne ait olması gerekir. Bilinmeyen veya karma istemci geçmişi, özel DPD ayarları ve birden fazla cihaz hakkı kapsam dışındadır.
- Uygun hesapların sonraki girişinde normal ve mobil yanıt kontrolü (DPD) aralığı 60 saniye olur. Sunucu, kontrol mesajlarına da yanıt gelmediğinde eski bağlantıyı kendi mekanizmasıyla sonlandırır. Veri sayacının sıfır olması veya TCP kullanılması oturum kapatma nedeni değildir.
- Kapanış bildirimi kısa bir iletişim hatasıyla kaybolursa aynı oturum kimliğiyle bir kez daha gönderilir. Yeni girişler ikinci kez gönderilmez. Cihaz sınırı korunur.

## Kurulum ve sınırlar

Ana paneli ve ardından ilgili Node ajanını güncelleyin. VPN motorunun değişmesi veya yeniden başlatılması gerekmez. Ajan, bağlantı ayarlarını eşitleme sırasında yazar. Mevcut oturum eski ayarlarıyla devam eder. Telefonu veya müşteriyi kapatıp açmanız gerekmez.

Kontrol aralığı, kapanış süresi değildir. Stok ocserv 1.3.0 zamanlama denemesinde tamamen yanıtsız TCP kontrol kanalı yaklaşık 3–4 dakikada kapandı. Uygulama yeniden denemeyi bıraktıysa kullanıcı tekrar bağlanmalıdır. Telefon arka planda daha sık yanıt verdiği için pil tüketimi artabilir. Farklı bir telefona geçildiğinde sunucu yeni istemciyi ilk başarılı girişten sonra tanır ve sonraki eşitlemede karma hesapları varsayılana döndürür.
