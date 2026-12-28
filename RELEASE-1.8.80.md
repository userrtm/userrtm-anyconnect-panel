# v1.8.80 · Şifreli panel yedeği ve VPS taşıma

## Tam panel yedeği

**Ayarlar → Yedekler ve VPS taşıma → Tam panel yedeği ve VPS taşıma** bölümünden HTTPS üzerinden bir `.ugbackup` dosyası indirin. 12–256 karakterlik güçlü bir parola seçin. Parolayı dosyadan ayrı bir yerde saklayın. Şifreleme için scrypt ve AES-256-GCM kullanılır. Parola unutulursa bu paket açılamaz.

Paket yönetici ve müşteri verilerini, abonelik bağlantılarını, süreleri, cihaz ve trafik sınırlarını, kullanım kayıtlarını, sunucu ve tünel atamalarını, desteklenen VPN ayarlarını ve sertifika çiftlerini içerir. Panelin yönettiği WireGuard hub varsa yapılandırması ve özel anahtarı da korunur. İçe aktarma sırasında kimlik ve yapılandırma eşleşmesi kontrol edilir. Eski ZIP yedekleri ile Telegram yedekleri mevcut geri yükleme yolunu kullanır.

Bu paketin kapsamı panelin yönettiği verilerdir. Harici sunucuların yerel anahtarları, özel sistem betikleri, güvenlik duvarı, işletim sistemi, sertifika yenileme görevleri ve açık VPN oturumları taşınmaz. Hedefin panel HTTPS ayarları, API anahtarı ve Telegram ayarları korunur.

## Yeni VPS’e geçiş

1. Hedefe aynı panel sürümünü `--panel` ile kurun. Müşteri, Node, tünel veya WireGuard hub eklemeyin. Kaynakta PAM ile web girişi kullanılıyorsa hedefte de aynı entegrasyonu hazırlayın.
2. Hedefte dosyayı seçip parolayı girin ve deneme amaçlı geri yüklemeyi çalıştırın. Sihirbaz paketi geçici dizinde açıp dosyaları, veritabanlarını, VPN yapılandırmasını ve hedefi denetler. Önizleme çalışan hizmetleri değiştirmez. Müşteri, sınır, trafik kaydı, Node ve tünel sayılarını kaynakla karşılaştırın.
3. Dolu hedef, mevcut hub, sürüm farkı, yetersiz alan, açık oturum veya doğrulanamayan oturum durumu gerçek yüklemeyi engeller. Sorunu giderip önizlemeyi tekrarlayın. Önizleme onayı yalnızca aynı hedef ve aynı dosya için 10 dakika geçerlidir.
4. Gerçek geçişi bir bakım aralığına planlayın. Kaynağa yeni bağlantı ve değişiklik almayı durdurun, mevcut oturumların bitmesini bekleyin ve son yedeği alın. Eski hub’ı kapatın. Aynı kimliği iki VPS’te eşzamanlı çalıştırmayın. Hedefte son paketi yeniden denetleyip yüklemeyi onaylayın. Yükleyici hedefin önceki halini yedekler ve uygulama hatasında geri almayı dener.
5. Kaynağın yönetici hesabıyla giriş yapın. Kullanıcı yetkilerini, süreleri, abonelikleri, trafik ve cihaz sınırlarını karşılaştırın. DNS, güvenlik duvarı ve sertifika yenilemesini doğrulayın. Hub kullanıyorsanız kurulum betiğinin `--tunnel-hub` seçeneğiyle yeni uç adresini tanımlayın. Uzak girişleri ve Node bağlantılarını kontrol edin. Yeni trafik bilgisi için ajanların tekrar rapor vermesini bekleyin. Eski bekleyen Node komutları tekrarlanmaz.
6. Deneme bağlantısını doğrulayana kadar eski sunucuyu ve son yedeği saklayın. Geri dönüş gerekirse önce yeni hub’ı kapatın ve yeni verileri koruyun, ardından eski sunucuyu ve DNS hedefini geri alın.

## Disk ve teslimat takibi

- **Ayarlar → Güncelleme ve geri alma → Disk ve sürüm yedekleri** bölümünde boş alanı, yazılım yedeği sayısını ve kapladıkları alanı izleyin. Panel verilerinin bulunduğu bölümlerden birinde boş alan %10’un veya 512 MiB’ın altına indiğinde uyarı görünür.
- Otomatik temizlik başlangıçta kapalıdır. Son 3, 5, 10, 20 veya 30 yazılım yedeğini tutabilirsiniz. Temizlik bir sonraki başarılı güncellemeden sonra çalışır. Doğrulanmış geri dönüş noktası, müşteri verileri ve taşıma paketleri korunur.
- Telegram geçmişi bot ve sohbet hedefine göre ayrılır. Hedef değişince yeni hedefin ilk başarılı teslimi doğrulanana kadar eski hedefin başarısı gösterilmez.
- Panel ve Node ajanı güncellemeleri mevcut VPN motorunu korur. Gerçek bir VPS geçişi ayrıca planlanır.

## Yalıtılmış kurulum ve yükseltme testleri

Ubuntu 22.04, 24.04 ve 26.04 amd64 için ayrı QEMU makinelerinde temiz kurulum ve v1.8.79’dan yükseltme geçti. Üç yükseltmede de açık OpenConnect bağlantısı sürdü, ocserv işlem kimliği aynı kaldı ve veri yedeği oluştu. Kurulum arşivleri yerel diskteydi. Telegram denemelerinde örnek hedefler kullanıldı. [Taşıma, geri dönüş ve yeniden başlatma deneyini tekrarlama adımları](https://github.com/userrtm/userrtm-anyconnect-panel/tree/v1.8.80/tests/ubuntu80)
