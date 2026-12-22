# UserrTM AnyConnect Panel v1.8.50

## Mevcut tünelin girişini değiştirme

1. Tünelin mevcut alan adının A kaydını yeni giriş IPv4 adresine yönlendir. Panelin bu ad için yalnızca o adresi görmesi gerekir. Eski A ve AAAA kayıtlarını kontrol et.
2. **VPN sunucuları → Tünel ayarları** bölümünde mevcut tüneli seç. **Giriş IP’sini değiştir** bölümünü aç.
3. Giriş sunucuna uygun işlemi seç ve genel IPv4 adresini yaz.

**Aynı VPS, sadece IP değişti** seçeneği mevcut kayıt anahtarını ve WireGuard eşleşmesini korur. Kurulum komutunu tekrar çalıştırman gerekmez.

**Yeni VPS, tüneli yeniden kur** seçeneği bir saat geçerli yeni bir kayıt anahtarı oluşturur. Temiz giriş VPS’inde 80/TCP, 443/TCP ve 443/UDP boş ve erişilebilir olmalı. **Giriş kurulum komutunu kopyala** ile aldığın komutu yalnızca yeni giriş VPS’inde çalıştır. Kurulum istediğinde **Kayıt anahtarı** ile aldığın yeni anahtarı gir. Ana panel sunucusunu yeniden kurma.

Yeni VPS ilk geçerli kaydını gönderene kadar eski kayıt korunur. Bu sırada **Geçişi iptal et** ile yeni anahtarı iptal edebilirsin. Panel DNS kayıtlarını değiştirmez. Gerekirse DNS kaydını ayrıca geri al.

Yeni kayıt kabul edildiğinde eski girişin yetkisi kaldırılır. Bu tünelde açık oturumlar kesilebilir. Diğer tünellerin kayıtları, müşteri atamaları, kişisel bağlantılar ve varsayılan tünel korunur. Panel yeni girişin yönlendirmesini ve dış TLS bağlantısını tekrar kontrol eder. **Tünel etkinleştirildi** durumunu ve bir müşteri cihazından bağlantıyı doğrula.

Panel güncellemesi tek başına giriş IP’sini değiştirmez veya VPN hizmetini yeniden başlatmaz.
