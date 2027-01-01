# UserrTM · Node 26 · ocserv 1.6.1 r1

Bağımsız Ubuntu 26.04 amd64 Node için isteğe bağlı VPN motoru paketi. v1.8.102 yönetim ajanını ve sistemin ocserv 1.3.0 paketini temel alır. Ana panelin sürümü, müşteri atamaları, sertifikalar ve VPN yapılandırması değişmez. Otomatik panel dağıtımına dahil edilmemiştir.

## Kapsam

Node için mobile-recovery ve DTLS el sıkışma düzeltmelerini içerir. Ek indirme kontrolü yalnızca OpenConnect Java v9.12-dirty istemcisi Android veya boş platform adı bildirdiğinde uygulanır. İki yanıtsız DTLS kontrolü sonrasında indirme mevcut TLS kanalına aktarılır. DTLS yolu doğrulandığında indirme UDP'ye geri döner. İstemciden sunucuya olan UDP kesintisini çözmez. Fiziksel telefon veya operatör testi yapılmadı.

Motor geçişi o Node'un VPN hizmetini yeniden başlatır. Oturum varken veya oturum listesi okunamıyorsa geçiş yapılmaz. Geçiş anında yeni istemciler tekrar denemek zorunda kalabilir. Dışarıdan eşzamanlı bir bakım başlatmayın. İlk Node'un durumunu doğrulamadan başka bir Node'a geçmeyin.

## Kullanım

Önce güvenilir bir kaynaktan edinilen SHA-256 ile paketi doğrulayın. Yönetilen Node'da root erişimi, sistemin etkin ve sağlıklı olması, standart parola dosyası, çevrimiçi kabul kancaları, etkin DPD ve mobil DPD, kapalı sıkıştırma ve 25 saniyelik TCP geçiş ayarı gerekir. Alan adı olarak Node'un kayıtlı adresini kullanın. Örnek ad çalışmaz.

```bash
/usr/bin/python3 -I node26.pyz status node.example.test
```

- `status` çalışan motoru ve boş oturum durumunu denetler.
- `install` kilitler alınıp boş olduğu doğrulanırsa tek geçiş dener.
- `wait-install` terminal açıkken en fazla 30 dakika boşluk bekler. Bu sırada Ctrl+C ile iptal edilebilir. Kalıcı görev kaydetmez. Geçiş başladığında işlemin sonuçlanmasını bekleyin.
- `rollback` boş Node'da bu paketin hizmet seçimini kaldırarak dağıtım motoruna döner. Uygulama ve sistem paketleri güncellenmeden önce geri dönüş gereksinimi kontrol edilmelidir.

Başarılı geçişten sonra çalışan sürüm ve kimlik tekrar denetlenir. Çıkış kodu 3 geçiş için boşluk veya kilit doğrulanamadığını gösterir. Kod 1 işlem hatası, 2 kullanım hatası, 4 eski hizmetin doğrulanamadığı anlamına gelir. Hata olursa dağıtımı durdurun. Kod 4 için işlem kaydını ve hizmeti kontrol edin.

Sistem ikilileri yerinde kalır. Yeni dosyalar `/opt/userrtm-ocserv/1.6.1-mobile-recovery` altında, işlem kayıtları `/var/lib/userrtm-node26-maint` altında saklanır. Sadece ocserv.service için `96-userrtm-node-engine.conf` üzerinden salt okunur bağlama yapılır. Geri alma paket dosyalarını ve kurulum geçmişini saklar. Bakım kayıtları tam VPS yedeği yerine geçmez.

## Kaynak ve sınamalar

`node26.pyz` çalıştırılabilir Python ZIP paketidir. `node26-source.zip` aynı dizinde eksiksiz ocserv kaynak arşivini, değişiklikleri, derleme adımlarını, bakım kodunu ve sentetik testleri içerir. GPL v2 veya sonraki sürüm için COPYING ve NOTICE dosyalarına bakın. Kaynak tabanı [v1.8.102](https://github.com/userrtm/userrtm-anyconnect-panel/tree/5c9850c1fbbb8f469cdecd2e6afc138efa2fa6dd).

Derleme ortamı Debian 13 amd64, GCC 14.2, Meson 1.7.0 ve GnuTLS 3.8.9. Ubuntu 26.04 üzerinde GnuTLS 3.8.12 ile çalıştırıldı. PAM, systemd ve seccomp açık. LZ4, RADIUS, OATH, MaxMind ve GSSAPI modülleri bulunmaz. Kaynak dizininde normal kullanıcı ile `bash source/prepare-ocserv-161.sh --dependencies` bağımlılıkları listeler. `bash source/build.sh "$PWD/build-local"` yeni dizine derler. Araç zinciri değişirse çıktının özeti değişebilir.

İki arşivi doğruladıktan sonra boş bir çalışma klasörüne aşağıdaki şekilde açın. Yerel denetim, aynı ikililerle kaydedilmiş ağ ve hizmet deneylerini tekrar okur. Yeni QEMU denemeleri ayrı bir çevrimdışı lab80 kalıbı gerektirir. Konuk başlatıcılarını tek başına çalıştırmayın.

```bash
sha256sum -c SHA256SUMS
mkdir -m 700 kit
python3 -m zipfile -e node26-source.zip kit
python3 -m zipfile -e node26.pyz kit
bash kit/tests/local.sh
```

Ağ deneylerinde, 13 saniye boyunca sunucu çıkışındaki UDP engellendiğinde önceki motorlarla 0/260, bu sürümle iki ayrı çalışmada 172/260 paket ulaştı. İlk verinin ulaşması yaklaşık 4,4 saniye sürdü. Ters yöndeki engelde yükleme 0/260 kaldı. Simülasyonda Linux OpenConnect 9.12-3.3, Android uygulama kimliğini bildirdi. Test hizmeti yerel sertifika ve yapay hesap kullandı. Uzak panel yanıtı ile dış NAT denetimi taklit edildi.
