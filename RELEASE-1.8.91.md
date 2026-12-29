# v1.8.91 · Bağlantıyı kesmeden sunucu erişimi ekleme

## Sunucu erişimi

1. **Müşteriler → Diğer → Sunucu erişimi** bölümünü açın.
2. Mevcut izinleri seçili bırakın. Yeni bir node, tünel veya her ikisini ekleyin. **Tüm node’lar** ve **Tüm tüneller** seçenekleri gelecekte eklenen uygun sunucuları da kapsar.
3. **Kaydet** düğmesine dokunun ve değişikliği onaylayın. Panel ek izinleri hemen kaydeder. Açık VPN oturumları aynı sunucuda devam eder. Uzak node yeni izni ilk başarılı eşitlemede alır.

Örneğin Node 7 ve tüm tüneller seçiliyken Node 2’yi de işaretlerseniz müşteri VPN’i kapatmadan Node 2 izni eklenir. Mevcut bağlantı kendiliğinden Node 2’ye geçmez. Cihaz sınırı, parola ve abonelik süresi korunur.

## Sunucuya taşı

Tek hedef seçerken de birden fazla hedef seçerken de node ve tünelleri aynı listede adları ve alan adlarıyla görebilirsiniz. Örneğin iki node veya bir node ile bir tünel seçebilirsiniz. Hazır olmayan sunucular listede görünür ve seçilemez.

## Hangi işlem bekler?

- Bir izni kaldırırken veya genel erişimden belirli sunuculara geçerken açık oturumlar için bekleme koruması sürer. Tüm sunucuları tek tek seçmek, gelecekte eklenecek sunucuları kapsayan bir iznin yerini tutmaz. **Tüm node’lar** ana paneli kapsamaz.
- **Sunucuya taşı** ekranındaki **VPN kapanınca taşı** ve **Hemen taşı** seçenekleri korunur. Hemen taşıma, kaldırılan izne bağlı oturumu kapatabilir.
- Eski sürümde sıraya alınmış işlemler VPN kapanana kadar beklemeye devam eder. Sıradaki işlem yalnızca erişim ekliyorsa **Taşımayı iptal et** ile o isteği iptal edip **Sunucu erişimi** bölümünde yeni seçimi tekrar kaydedebilirsiniz.

Güncellemeyi kurmak tek başına müşteri izinlerini değiştirmez ve VPN motorunu yeniden başlatmaz.
