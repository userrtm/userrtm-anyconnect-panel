# v1.8.75 · Node VPN motoru ve mobil uyumluluk

## Yönetim ve teşhis

- Panel artık ajan sürümünü, çalışan ocserv sürümünü ve mobil derlemeyi ayrı gösterir. Ana süreç ve worker dosyaları karşılaştırılır. Eksik ya da eski ölçümlerde eşleşme bildirilmez.
- UDP dinleyicisinin sahibi, yerel yönlendirme ve UFW izin kuralı ayrı denetlenir. Bu kontroller tek başına dış ağdaki UDP erişimini doğrulamaz.
- Yeni node kurulumları ana sunucunun sıkıştırma ve MTU keşfi ayarlarıyla başlar. Yönetilen node üzerinde etkin sertifika yenilemesinde ana sürece yeniden yükleme sinyali gönderilir ve sunulan sertifikanın alan adıyla birlikte doğrulanması beklenir.

## Bağımsız node motoru

Ajan güncellemesi çalışan VPN motorunu korur. Güncel ajanın ilk raporundan sonra, desteklenen daha yeni bir ana sunucu derlemesi için node kartında ayrı bir eşitleme işlemi görünür. Ana sunucuya, tünel yönlendirmesine ve müşteri yetkilerine müdahale edilmez.

- Yayımlanan paket Ubuntu 24.04 amd64 içindir. Doğrulanan ocserv 1.6.1 kaynak arşivi, derleme betiği, lisans ve altı derleme pakete dahildir. Yalnızca eksikse Ubuntu’dan libtalloc2 ve libprotobuf-c1 kurulur. Paket yöneticisi başka bir değişiklik önerirse işlem durur.
- Derlemeye göre tek form, mobil uyku ve DTLS veri akışı düzeltmeleri ana sunucuyla aynı sürümden uygulanır. İstemciye ve kullanılan doğrulama yöntemine bağlı giriş akışları korunur.
- Oturum varsa, oturum listesi okunamıyorsa veya giriş sürüyorsa geçiş yapılmaz. Boş sunucuda kısa süreliğine yeni girişler bekletilebilir veya yeniden deneme gerekebilir. Önceki ayarlar yedeklenir. Geçiş başarısız olursa önceki hizmet ayarları geri yüklenir ve sağlık denetlenir.
- İşlem kendiliğinden tekrarlanmaz. Sonuçta sürüm, derleme ve dosya eşleşmesini kontrol edin. Hız ve uyumluluk ayrıca gerçek cihazda doğrulanmalıdır. Mobil senaryolar laboratuvarda protokol düzeyinde test edilir.
