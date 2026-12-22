# UserrTM AnyConnect Panel v1.8.49

## Bağlantı neden bekliyor?

**Ayarlar → VPN bağlantı teşhisi** altında yönetilen tüneli seçin ve **Bağlantıyı test et** düğmesine basın.

- Dış TCP ve TLS kontrolünün toplam süresini ve deneme sayısını görebilirsiniz. İkinci deneme başarılı olursa ilk denemedeki gecikme de süreye dahildir. Ölçüm ana sunucudan yapılır. Telefonun indirme hızını ölçmez.
- Panel, yönetilen tünelde dış bağlantıyı ve bağımsız medya kontrolünü aynı anda sınar. İsteğe bağlı oturum sorgusu için bir saniye bekler. Zaman aşımında eksik sonuçları sıfır olarak göstermez. TCP kuyruğunu dış kontrolden hemen sonra örnekler.
- Ana sunucuda bağlı ve diğer durumdaki oturumlar tüm girişleri kapsar. Tünelin DTLS ve TLS sayıları yalnızca seçilen girişi kapsar.
- Panel, varsa ocserv yapılandırmasındaki genel bağlantı sınırını, bağlantı aralığını ve doğrulama süresini gösterir. Dosyadaki değerler çalışan servisin bunları yüklediğini kanıtlamaz. Açık dosyalar, sistem görevleri ve TCP kuyruğu ayrı ölçülür.
- Son bir saatteki en son 128 eşleşen günlük kaydında bağlantı sınırı, açık dosya sınırı veya işlem oluşturma hatası bulunursa ilgili saat gösterilir. Eski bir uyarı tek başına güncel kesintinin nedenini göstermez. Tanılamaya müşteri adı, IP adresi veya ham günlük eklenmez.

## Güncelleme

**Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Gerekirse **Panel sürümleri ve geri alma** bölümünden önceki sürüme dönün. Bu sürüm VPN servisini otomatik yeniden başlatmaz. Müşteri profilleri, bağlantı sınırları, DNS, MTU, WireGuard ve sertifika doğrulaması korunur.
