# Video ve MTU testi

## Çalışan oturumu inceleme

**Müşteriler → Şu an çevrimiçi** bölümünde ilgili girişi açın. **Ölç → Video ve MTU testi** ile aynı hesaba ve girişe ait tek bir oturumu inceleyebilirsiniz. Önce video oynarken, ardından takılma sırasında ölçüm yapın. İki ölçüm arasında ağı, profili ve videoyu değiştirmeyin.

- Panel önce oturumun indirme hızını ve TCP trafiğini ölçer. Ardından küçük, 1200 bayta kadar olan ve tünelin izin verdiği en büyük boyuttaki IPv4 paketlerinin yanıtlarını karşılaştırır. Gerekirse iki ara boyutu da sınar.
- Sonuç, dört denemede de yanıt alınan en büyük deneme boyutunu gösterir. Telefon yanıt vermiyorsa sonuç belirsiz kalabilir. Trafik sayacı oturumun tamamını kapsar. Bu ölçümler tek başına videonun neden durduğunu göstermez.
- Test yönetici isteğiyle çalışır. Video içeriğini okumaz. Müşteri ayarlarını, MTU değerini veya bağlantı türünü değiştirmez. Oturum değişirse ölçüm iptal edilir.

## iPhone için ayrı sunucu denemesi

Paneli güncellediğinizde çalışan VPN sürümü korunur. İsteğe bağlı `1.6.1-mobile-adaptive` derlemesi, `mobile-recovery` sürümünün ekran kilidi ve tek yönlü trafik denetimlerini içerir. iOS oturumunda büyük paketler gönderilirken iki farklı boyutta DTLS yoklaması yapar. Art arda iki denemede yalnızca 1200 baytlık ölçüm yanıtlanırsa büyük paketleri geçici olarak oturumun mevcut TLS bağlantısına yönlendirir. İki başarılı tam boy yanıt sonrasında büyük paketler de DTLS kullanabilir. İstemcinin dolgulu yoklamalara yanıt vermemesi tek başına bu geçişi tetiklemez.

Bu özellik tüm oturumu TCP’ye zorlamaz. Tek bir uygulamaya özgü değildir. Ek yoklamalar az miktarda trafik oluşturur. Gerçek iPhone ve kullanılan ağ üzerinde karşılaştırmalı doğrulama gerekir.

## Bakım ve geri dönüş

Dört etkin giriş ile önceden kaldırılmış giriş kayıtları için geçiş denetimi güncellendi. Mevcut girişler, sertifikalar ve yapılandırma doğrulanır. Deneme öncesi yedek ve otomatik geri dönüş korunur.

Yalnızca ayrı bir test sunucusunda veya oturum olmayan bir bakım aralığında, onaylanmış `mobile-recovery` üzerine uygulayın. Sunucu denemesi ve geri dönüş VPN hizmetini yeniden başlatır.

1. Sürüm dizininden `sudo bash scripts/prepare-ocserv-161.sh --mobile-adaptive` ile ayrı dizine derleyin. Aynı komuta `--verify` ekleyerek kontrol edin.
2. `sudo python3 -I scripts/ocserv-transition.py --mobile-adaptive check` ile ön denetimi yapın. Hata varsa durun.
3. Bağlı müşteri yokken aynı komutta `check` yerine `trial` kullanın. Süreci `status` ile izleyin.
4. Yeni bir bağlantıda veri akışını doğruladıktan sonra denemenin başlangıcından itibaren 10 dakika içinde `confirm` kullanın. Onay verilmezse önceki sürüme otomatik dönülür. Onaylı denemeden geri dönmek için oturum olmayan bir bakım aralığında `rollback` kullanın.
