# v1.8.86 · Node ve tünel yönetimi

## Seçilen müşterileri taşıma

1. **Müşteriler → Toplu erişim** ekranını açın. Ad, not, hesap durumu veya mevcut tünelle arama yapıp müşterileri seçin. Bir sunucunun kartındaki **Yalnız bu sunucuya taşı** düğmesi o hedefi hazır seçer.
2. **Node’a taşı** ile tek bir node, **Yalnızca seçtiğim tünel** ile tek bir tünel, **Seçtiğim tünellerden herhangi biri** ile bir veya daha fazla tünel belirleyin. Bu üç işlem seçilen hesapların diğer node ve tünel izinlerini kaldırır. Yalnızca hazır hedefler kullanılabilir.
3. **Kaydet** ile önceki ve yeni izinleri, taşınacak hesapları ve atlanan müşterileri inceleyin. **Onaylıyorum** ile değişikliği uygulayın. Onaydan önce oturumlar ve izinler tekrar denetlenir. Önizleme iki dakika geçerlidir.

Açık oturumu olan veya oturum durumu doğrulanamayan hesaplar bu üç işlemde atlanır. Otomatik sıra oluşturulmaz. Müşteri VPN’i kapattıktan veya sunucudan güncel bilgi geldikten sonra o hesabı yeniden seçin. Eski izin ekleme, çıkarma ve aktarım işlemlerinde bağlantı kesilebilir. Onay ekranındaki etkiyi kontrol edin.

## VPN sunucuları

- Tüneller ve node’lar geniş ekranda yan yana, telefonda art arda görünür. Üstteki iki sayaç ilgili bölüme götürür. **Genel VPN erişimi** her iki listenin altında etkin ve yedek sunucuları özetler.
- Tünel ayarları seçilen kartın altında açılır. Mevcut bilgiler hemen görünür. Arka planda güncel bilgiler alınırken yazılan IP ve odak korunur.
- Node ayarlarında IP ve alan adı ayrı değiştirilebilir. DNS kaydını yöneticinin güncellemesi gerekir. Gerekiyorsa node üzerinde sertifika adımını tamamlayın. Ajan, DNS ve TLS kontrolleri sonrasında yeni adresi onaylayın.
- Node’u panelden kaldırma işlemi öncesinde müşteri, oturum, tünel ve yönlendirme bağımlılıkları kontrol edilir. Bu işlem VPS’i silmez. Süresi bitmiş motor eşitleme istekleri geçmiş istek olarak gösterilir.

## v1.8.83 sonrasında bu yayına dahil edilenler

- [v1.8.84](RELEASE-1.8.84.md) ile daha hızlı menüler, telefonda kompakt müşteri satırları, tek onay penceresi ve bireysel node seçiminden ana panel seçeneğinin kaldırılması.
- [v1.8.85](RELEASE-1.8.85.md) ile bir veya iki saatlik test hesabı, tek dokunuşla kullanıcı adı ve parola üretimi, süresi dolan hesapların isteğe bağlı olarak üç veya yedi gün sonra çöp kutusuna taşınması. Varsayılan işlem elle silmedir.

Güncelleme kendiliğinden müşteri taşımaz veya VPN motorunu değiştirmez. Güncellemeden önce panel yedeği alın.
