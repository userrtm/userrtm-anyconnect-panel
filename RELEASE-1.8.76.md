# v1.8.76 · Ubuntu 22.04 ve 24.04 için Node motoru

Bu düzeltme v1.8.75 sürümünün ayrı VPN motoru güncellemesini Ubuntu 22.04 amd64 sunuculara da getirir. İki Ubuntu sürümünün paketleri aynı ocserv 1.6.1 kaynak kodundan, aynı mobil düzeltmelerle ayrı ayrı derlenir. Sistem kitaplıkları ve çalıştırılabilir dosya özetleri farklı olabilir.

- Standart paket dışındaki derlemelerde, yeni DTLS bağlantısı kurulurken çalışan süreç GnuTLS’in yeniden iletim süresini izler. Paket gelmediğinde bir sonraki genel bakım denetimini beklemez. Kurulmuş bağlantıların süreleri ve kimlik doğrulama değişmez.
- Ajan, desteklenen Ubuntu sürümünü bildirir. Paket seçimini ilgili node yapar. Farklı işletim sistemi için hazırlanan paket kabul edilmez. Panel doğrulama, indirme ve hazırlık hatalarını ayrı gösterir.
- Önce paneli ve ilgili ajanı güncelleyin. Node kartındaki **VPN motorunu eşitle** işlemi paketi doğrular. Çalışan oturum varsa VPN hizmeti korunur.
- Meşgul sonucundan sonra **Boşalınca eşitle** ile en fazla 24 saat bekleyebilirsiniz. Beklerken iptal edilebilir. İlk uygun raporda yalnızca bir kez geçiş denenir. Yerel denetim herhangi bir oturum bulursa, liste okunamazsa veya yeni bir müşteri bağlanırsa geçiş durur. Yeni girişler boş sunucudaki geçiş sırasında kısa bir süre bekleyebilir.
- Adres, müşteri yetkileri, yönlendirme ve VPN ayarları korunur. Başarılı geçişi node kartındaki çalışan ocserv sürümünden ve mobil derleme adından kontrol edin. Fiziksel telefonlarda hız ve uyumluluk ayrıca doğrulanmalıdır.
