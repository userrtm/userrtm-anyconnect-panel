# v1.8.93 · Panel ve abonelik açılışı, sunucu listesi ve node girişi

## Panel ve sunucu erişimi

- Müşteriler ekranı açılırken servis günlükleri, güvenlik duvarı ve ağ kontrolleri listeyi bekletmez. Sürüm denetimi ilk veriler geldikten sonra başlar. Tarayıcı destekliyorsa panelin JavaScript ve CSS dosyaları sıkıştırılarak gönderilir.
- **Sunucu erişimi** açıldığında mevcut tünelleri ve node’ları hemen görebilir, arayabilir ve sıralayabilirsiniz. Panel yalnızca seçilen müşterinin güncel izinlerini ister. Doğrulama bitene kadar seçim ve kayıt kapalı kalır. Bekleyen taşımalar korunur.

## Kişisel abonelik bağlantısı

- Hesap ve bağlantı doğrulanınca uygulama seçimi açılır. Trafik ve cihaz bilgileri arka planda yüklenir. Uygulama seçildiğinde güncel sunucu izinleri yeniden kontrol edilir.
- İlk okuma kısa süreli teknik bir hatayla kesilirse panel bir kez daha dener. Geçersiz bağlantılar ve giriş kodu istekleri tekrarlanmaz. Geçici hatalarda **Tekrar dene** seçeneği görünür.
- Geçerli bir hesabın kayıtlı parola kopyası çözülemezse kurulum sayfası parola alanını boş gösterir. Mevcut VPN parolası değiştirilmez ve otomatik giriş kodu üretilmez. Bu durumda mevcut parolanızı elle girin.

## Node giriş formu

Panel güncellemesi çalışan VPN motorunu değiştirmez. Tek form seçeneği için node yönetim ajanını da güncelleyin ve yeni raporu bekleyin. Uygun eski motor algılandığında **VPN sunucuları** bölümünde ilgili node’un motor seçeneklerini açın.

Ana sunucuda mobile-relay kullanılıyorsa uygun Ubuntu 22.04 ve 24.04 amd64 node’larda **Tek giriş formunu etkinleştir** seçeneği 1.6.1 mobile-recovery motoruna geçiş sağlar. Diğer uyumlu kurulumlarda mevcut motor eşitlemesi kullanılır. Geçiş yalnızca yönetici onayıyla, seçilen node’da ve açık oturum yokken yapılır. Yeni girişler kısa süre bekleyebilir.

Destekleyen Cisco ve OpenConnect istemcilerine kullanıcı adı ve parola aynı formda gönderilir. OneConnect uyumluluğu için iki ayrı adım korunur. Formun görünümü istemciye bağlıdır.
