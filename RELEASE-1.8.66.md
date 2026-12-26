# v1.8.66 · iPhone bağlantısı ve OneConnect

Panel güncellemesi ocserv’i değiştirmez, VPN’i yeniden başlatmaz ve müşteri ayarlarını topluca değiştirmez. Ek araçlar bu sürümün kaynak arşivindeki `scripts/` dizinindedir. Yalnızca yöneticinin ayrıca başlattığı işlemlerde çalışır.

## Video durakladığında

Çevrimiçi listesinden bir oturum için **Ölç** seçildiğinde sunucu, ICMP testinden önce yaklaşık üç saniye boyunca tünel sayaçlarındaki değişimi ölçer. Cihaza giden ve cihazdan gelen veri, boş aralıklar ve tek yönlü akış ayrı gösterilir. Aynı işlem ve bağlantı doğrulanabildiğinde TCP sayaçları da görünür. Test devam ederken oturum değişirse sonuç gösterilmez. Gövde, parola ve çerez yakalanmaz.

- DTLS ve TLS etiketleri oturumun bildirdiği protokolü gösterir. TCP kontrol mesajlarını da taşır. Sunucudan cihaza veri gitmesi teslimatı veya kesintisiz video oynatımını kanıtlamaz.
- Büyük paket yanıtları 0/2, 1/2 veya 2/2 olarak ayrılır. Yanıt alınamıyorsa cihaz ICMP'yi filtreliyor olabilir.
- Yavaşlama izlemesi açıkken yetersiz trafikle geçen ölçüm aralığı bir girişin sağlıklı olduğuna kanıt sayılmaz. Tek başına kullanıcıları başka girişe taşımaz.

## İsteğe bağlı tek hesap karşılaştırması

Yerel test hesabında aynı ağ, cihaz, video, kalite ve girişi kullanın. Tek açık oturumla ölçüm penceresini kapatmadan üç dakika içinde iki farklı protokolde ölçüm yaparsanız son iki hız yan yana görünür. Başlangıç süresini ve duraklamaları da karşılaştırın. Ekrandaki hız, video oynatıcısının tampon durumunu ölçmez.

Doğrulanmış sürüm dizininden `sudo python3 -I scripts/client-transport.py HESAP status` kayıtlı tercihi gösterir. Son parametre olarak `tcp` bu hesaba ait yeni bağlantılarda UDP’yi kapatır. `auto` yalnız bu aracın eklediği kuralı kaldırır. Her değişiklikten sonra test cihazını yeniden bağlayın. Hesabı kullanan diğer cihazların yeni bağlantıları da etkilenir. Özel bir UDP kuralı varsa işlem durur. TCP bazı ağlarda daha yavaş olabilir.

## OneConnect uyumluluğu

Ayrı 1.6.1 derlemesi, desteklenen Clavister istemci adları ve düz parola doğrulaması için kullanıcı adı ve parola formlarını sırayla iletir ve eski XML başlığını kullanır. Cisco ve diğer istemcilerin varsayılan giriş akışı korunur. Doğrulama, oturum sınırları ve çerez denetimi devam eder. Arşivler izole derleme ortamında Python ile açılır.

Bu seçenek, panelin kontrollü geçişiyle standart 1.6.1’e geçmiş ve geçişi onaylanmış ana sunucular içindir. Panel v1.8.66, kök kullanıcıya ait korumalı sürüm dosyaları ve derleme bağımlılıkları gerekir. Önce ayrı bir deneme ortamında değerlendirin.

1. `sudo bash scripts/prepare-ocserv-161.sh --oneconnect` ayrı bir dizinde hazırlar. `--oneconnect --verify` ile denetlenebilir. Bu adım çalışan hizmeti değiştirmez.
2. `sudo python3 -I scripts/ocserv-transition.py --oneconnect check` standart kurulumu ve girişleri denetler.
3. Yalnız bakım sırasında, aktif oturum yokken aynı komutta `check` yerine `trial` kullanılır. Yerel yedek alınır ve hizmet yeniden başlatılır. Deneme sırasında yapılandırmayı değiştirmeyin ve sunucuyu yeniden başlatmayın.
4. Aynı `--oneconnect` seçeneğiyle `status` sonucu gösterir. Gerçek cihaz kontrolleri başarılı olursa başlangıçtan itibaren on dakika içinde `confirm` kullanılır. Onay gelmezse zamanlayıcı standart 1.6.1’e dönmeyi dener. `rollback` elle geri döner. İlk 1.3.0 yedeği korunur. İki bakım işlemi için aynı sürümün araçlarını kullanın.

## Doğrulama kapsamı

GitHub Actions geçici makinelerde beş WireGuard girişi, üç sunucu derlemesi, sentetik Cisco ve Clavister XML girişleri, Linux OpenConnect ile TCP ve DTLS, iki yönlü veri, bağımsız indirme akışı, yeniden bağlantı, oturum sınırları ve zamanlayıcılı geri dönüşü sınar. Gerçek iPhone uygulamasının davranışı ve operatör hattındaki video performansı ayrıca doğrulanmalıdır.
