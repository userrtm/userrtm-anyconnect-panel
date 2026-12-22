# UserrTM AnyConnect Panel v1.8.48

## VPN bağlantıları

- Parola ve hesap doğrulaması, salt okunur panel işlemleriyle eşzamanlı çalışabilir. Tek kullanımlık giriş kodları tüketilmeden önce özel kilit altında tekrar doğrulanır.
- Trafik veritabanı meşgulse bağlantı sırasında isteğe bağlı cihaz kaydı için kilit bekleme süresi 150 ms ile sınırlıdır. Oturum kapanışındaki trafik sayaçlarının yazma süresi korunur.
- Ortak cihaz rezervasyonu kullanmayan yerel oturumlarda kapanış işlemi, hesap kilidini yeniden almaz. Müşteri ve tünel yetkilendirmesi ile cihaz sınırları korunur.
- Eski kurulumlarda eksik kalan tünel kimliği ilk olumlu yönlendirme bildiriminde tamamlanır. Doğrulanmış ve değişmeyen girişlerde olağan 45 saniyelik TLS kontrol aralığı tekrar uygulanabilir.

## Panel ve teşhis

- VPN sunucuları ekranındaki otomatik sorgular sırayla çalışır. Canlı trafik okuması 0,8 saniyede yanıt alamazsa eksik ölçümleri sıfır olarak göstermez.
- **Ayarlar → VPN bağlantı teşhisi → Bağlantıyı test et** ekranı uygun sistemlerde ana sunucunun en dolu TCP dinleme kuyruğunu ve ocserv görev sayısını gösterir. Değerler o andaki durumu yansıtır. WireGuard hız testi giriş ve ana sunucu arasını ölçer.
- Oturum ölçümü sırasında kısa hesap güncellemeleri için her kimlik kontrolünde en fazla 120 ms beklenir. Kayıt hâlâ meşgulse panel bunu ayrıca belirtir. Eski ölçüm gösterilmez.
- Onaylı kurtarma sonrası servis başlangıç saati güncellenir. Otomatik VPN yeniden başlatma eklenmedi.

## Kurulum

Ana panelde **Ayarlar → Panel güncellemesi → Sürümü kontrol et → Güncellemeyi yükle** yolunu izleyin. Giriş sunucularını yeniden kurmanız veya müşterilere yeni profil vermeniz gerekmez. DNS, MTU ve WireGuard ayarları korunur. Geri dönüş için **Ayarlar → Panel sürümleri ve geri alma** bölümünü kullanabilirsiniz.
