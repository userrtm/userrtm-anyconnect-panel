# v1.8.97 · Kişisel yedek sunucular, izleme ve yerel yedekleme

## Müşteri erişimi

- **Müşteriler → Tek sabit sunucu** filtresiyle tek bir Node veya yönetilen tünel atanmış hesapları bulun. **Sunucu erişimi → Yedek ekle** ile bir hesap için hazır ikinci sunucuyu seçin. Önizlemeyi kontrol edip onaylayın. Mevcut sunucu birincil kalır. Bu işlem müşterinin açık oturumunu kapatmaz.
- Güncelleme mevcut hesaplara yeni izin vermez. Kişisel profil, yalnızca o hesabın izinli sunucularını içerir. Yeni Node’un yetkileri eşitlemesi gerekir. Tünel yedeği için WireGuard durumunun da doğrulanması gerekir.
- Birincil sunucu 95 saniyeden uzun süre rapor vermediğinde veya arıza doğrulandığında uygun yedek, kişisel bağlantı ya da profil yeniden alındığında öne çıkar. Kısa dalgalanmalarda sıra korunur. İstemcinin daha önce indirdiği profil kendiliğinden güncellenmeyebilir. Açık bir VPN bağlantısı başka bir sunucuya taşınmaz.
- Ortak profilin otomatik geçişi ayrı bir ayardır. İki uygun ortak Node gerektirir. Mevcut seçimler ve yük dengeleme tercihleri korunur. Başka bir yönetici seçimi değiştirdiyse eski onayla işlem yapılamaz.

## Node ve panel

- Süresi biten IP değişikliği artık güncel kapasite ölçümünü gizlemez. Adres değiştiğinde eski kapasite ve arıza ölçümleri temizlenir. Yeni eşitleme beklenirken trafik sayaçları korunur.
- Eski ajanlarda doğrulanamayan dinleyici ve IP havuzu verileri ayrıca belirtilir. Oturum sınırına ulaştığı bilinen sunucular kişisel yedek olarak seçilmez. Yeni ölçümler için Node yönetim ajanını ayrıca güncelleyin. Panel güncellemesi VPN motorunu değiştirmez.
- Sunucu listesi hazırlanırken müşteri kayıtlarındaki ikinci okuma kaldırıldı. Görünen izleme ekranları güncel ölçümleri alır. Dış adres denetimleri ile sunucu üzerinde yapılan denetimler ayrı gösterilir.

## Ayarlar ve bayi entegrasyonu

- Ortak profilin otomatik geçişi ve yük dağıtımı, bilinen oturum sınırına ulaşmış bir Node’u yeni hedef olarak seçmez. Dolu bir hedef için bekleyen geçiş sayacı sıfırlanır. Mevcut atamalar değişmez.
- Dil değiştirirken DNS, abonelik ve sunucu adreslerinde kaydedilmemiş taslaklar korunur. İlk yedek adresi yazdığınız anda profil sırasını seçip tek seferde kaydedebilirsiniz.
- Seller, yeni müşteri oluştururken doğruladığı bayi adını ve kullanıcı adını isteğe bağlı `dealer` nesnesiyle gönderirse panel bunları UTC zamanıyla yönetici notuna ekler. Bilgi gönderilmezse panel bayi tahmini yapmaz. Var olan hesaplara toplu not eklenmez. Entegrasyon alanları ve silme işleminin gerektirdiği profil kimliği [API belgesinde](README.md) açıklanmıştır.

## Yedekler ve güncelleme

- Doğrulanmış yedek anahtarı varsa bu sürümün güncelleyicisi ve normal geri yükleme işlemi yerel veri kopyalarını şifreler. Parolayı sunucu dışında saklayın. Geçerli anahtarla şifreleme başarısız olursa işlem durur.
- İlk geçişte v1.8.96 veya daha eski bir panel kendi güncelleyicisiyle ZIP oluşturabilir. İlk kopyanın da şifrelenmesi için anahtarı doğrulayıp yeni sürümün doğrulanmış kurucusunu `--panel` ile kullanın. Anahtar kullanılamadığında yöneticiye özel ZIP oluşturulur. Bozuk verinin kurtarma kopyası da şifresizdir. Eski arşivler dönüştürülmez.
- Disk özeti geçici alanı, veri ve yedek dizinlerini ayrı gösterir. ZIP ve şifreli veri yedekleri için son 30 kopya ayrı tutulur. Eski yazılım kopyalarının otomatik temizliği varsayılan olarak kapalıdır.
