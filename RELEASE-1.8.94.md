# v1.8.94 · Yönetici oturumları, Node eşitlemesi ve yedekleme sırasında VPN erişimi

## Yönetici hesabı

- Terminalde yönetici adı veya parolası değiştirildiğinde müşteri kurulum parolalarını, Node ve tünel anahtarlarını koruyan kalıcı anahtar değişmez. Daha önce kaybedilmiş anahtarlar bu güncellemeyle geri getirilemez.
- Panel, yönetici oturumunu her istekte güncel hesap bilgileriyle doğrular. Ad veya parola değişikliğinden sonra aynı hesaba ait diğer tarayıcılar da yeniden giriş ister. Diğer yönetici hesapları etkilenmez.

## Node eşitlemesi

- Genel bir HTTP 401 yanıtı geçerli hesap listesini boşaltmaz ve 600 saniyelik geçerlilik süresini uzatmaz. Panelin açık kimlik reddi geldiğinde yerel erişim kaldırılır.
- Süre dolduğunda merkezi giriş denetimi ve iki bağlantı kancası etkinse yeni girişler kapalı tutulur. Ajan güncel hesap listesini bir kez ister. Geçerli yanıt alınamazsa erişim kaldırılır. Merkezi denetim bulunmayan Node’larda önce erişimi kapatma davranışı korunur.

## VPN girişleri ve yedekleme

- Telegram ve güncelleme öncesi yedeklerinde dosyalar okunup veritabanı görüntüleri sabitlendikten sonra müşteri kilidi bırakılır. SQLite kopyalama, sıkıştırma, arşiv doğrulama ve şifreleme bu kilidi tutmaz.
- Aynı anda süresi dolan hesapların parola kayıtları tek geçişte kilitlenir. Müşteri bilgileri diske kaydedilemezse önceki parola dosyası geri alınır. Oturum kapatma denemesi sürer.

## Güncelleme notu

Güncellemeden sonra açık yönetici oturumlarında yeniden giriş gerekir. Node eşitlemesi için ilgili Node yönetim ajanı da bu sürüme güncellenmelidir. VPN motoru değişmez. Önceki sürüme dönülürse o sürümün kabul ettiği ve süresi dolmamış eski yönetici çerezleri yeniden geçerli olabilir.
