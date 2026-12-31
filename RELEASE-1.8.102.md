# v1.8.102 · Panel ve Node bağlantı kararlılığı

## Panel

- Panelin HTTPS hizmeti, el sıkışması veya ilk istek başlıkları eksik kalan bağlantıları birlikte bekletir. Bu aşamadaki bekleme süresi altı saniyedir. Form ve yedek yüklemeleri için mevcut kurallar korunur.
- Birden fazla ekran aynı anda sürüm denetimi istediğinde tek sorgu çalışır. Yavaş sorgu arka planda tamamlanabilir. Doğrulama tamamlanmadan güncelleme başlatılmaz.
- Durum sorguları ve eşitleme işlemleri müşteri verisine erişmek için en fazla iki saniye kilit bekler. Başlamış kayıt işlemi tamamlanır. Geçici yoğunlukta ilgili okuma istekleri HTTP 503 ile yeniden deneme süresini bildirir.

## VPN ve Node

- Ortak cihaz sınırı hesaplanırken kapanışı doğrulanmış eski bağlantı nedeniyle kalan oturum kapatılmaz. Node'a henüz iletilmemiş otomatik bağlantı kesme kararında, korunacak oturum değişmişse karar iptal edilir ve güncel kayıtlar beklenir.
- Node, isteğe bağlı DNS ve HTTPS kontrollerini yerel kontrollerle birlikte yürütür. Bozuk önbellek kaydı eşitlemeyi engellemez. Kullanım raporunun yanıtı yarıda kesilirse başarılı eşitleme geçerli kalır.

## Geçiş

Ana panel önce güncellenebilir. Node tarafındaki iyileştirmeler için ilgili yönetim ajanı da güncellenmelidir. VPN motoru değişimi gerekmez. Müşteri atamaları, erişim kuralları, bağlantı sınırları, DNS, MTU ve port ayarları korunur. Panelin erişilemediği sırada yeni girişler merkezi doğrulamayı bekleyebilir. Mevcut yetkilendirme süresi uzatılmaz.
