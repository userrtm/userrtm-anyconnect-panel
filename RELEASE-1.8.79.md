# v1.8.79 · Ubuntu uyumluluğu ve kurulum iyileştirmeleri

Ana panelin kurulum ve yükseltme denemeleri Ubuntu 22.04, 24.04 ve 26.04 amd64 üzerinde geçti. v1.8.77’den doğrudan güncelleme desteklenir. v1.8.78 için hazırlanan değişiklikler bu sürüme dahildir.

## Kurulum ve yönetim

- Yarım kalan ilk panel kurulumunu aynı sürümle son kayıtlı adımdan sürdürün.
- SSH üzerinden yönetici hesabını düzenleyin. Panel portu değişirken yeni adresi doğrulayana kadar önceki portu açık tutun.
- Node kurulumunda kayıtlı panel adresini yeniden kullanın. Durum ekranında yeni ve eski ölçümleri ayırt edin.
- [Kurulum, port değişikliği ve geri dönüş ayrıntıları](https://github.com/userrtm/userrtm-anyconnect-panel/blob/v1.8.79/RELEASE-1.8.78.md)

## Ubuntu ve motor seçimi

- Kurulum betiği Ubuntu kimliğini, sürümünü ve paket mimarisini okuyup seçilen rolle beraber gösterir. Ubuntu türevlerini yalnızca açıklamalarında Ubuntu geçtiği için kabul etmez. Deneme kapsamı dışındaki mimarilerde uyarı verir.
- Yönetim ekranı ana panelin, Node ajanının ve tünel girişinin bildirdiği sistemi ayrı gösterir. Ajan bilgisi eski veya geçersizse arayüz doğrulanmamış bir sistem adı yazmaz.
- Ubuntu 26.04 amd64 için ocserv 1.6.1’in altı çeşidi ayrı paketlenebilir. Arşiv seçimi sürüme ve mimariye bağlıdır. Doğru olmayan dağıtıma ait paket reddedilir. Otomatik 26.04 motor değişimi bu sürümde kapalıdır.
- Jammy üzerinde doğrudan kaynak derlemesi için güvenlik güncellemelerini almış ve arşiv filtresini destekleyen sistem Python’u gerekir. Kaynağın SHA-256 değeri tüm indirme adreslerinde aynı sabit değerle kontrol edilir.

## Ubuntu 22.04 bağlantı düzeltmesi

Jammy’nin ocserv 1.1.3-1 paketiyle panel ve 443 dinleyicileri açıldığı halde gerçek istemci bağlantısı TLS aşamasında kesildi. Sunucu günlüğünde futex hatası göründü. Bu bulgu [Ubuntu hata kaydı 1975550](https://www.mail-archive.com/ubuntu-bugs@lists.ubuntu.com/msg6032534.html) ile uyumluydu.

Temiz 22.04 amd64 kurulumunda bu paketle karşılaşılırsa kurucu, dağıtımın dosyalarını koruyup yalnızca ocserv hizmeti için 1.6.1’in standart derlemesini seçer. Worker yalıtımı açık kalır. Çevrimiçi kurulumda aynı sürümün başarılı ana dal testleri ve Ubuntu 22.04 paketinin SHA-256 özeti doğrulanır. Doğrulama başarısız olursa kurulum tamamlandı olarak işaretlenmez.

Mevcut panel güncellemesi çalışan VPN motorunu değiştirmez. Bu nedenle 1.1.3-1 sorunu olan mevcut bir sunucuya yalnızca panel güncellemesi uygulamak yeterli olmaz. Eski sistemde motor geçişini planlarken önce oturumları, yedeği ve önceki çalışma durumuna dönüş yolunu doğrulamak gerekir. Ubuntu 22.04 yükseltme denemesi, 1.6.1 ile çalışan v1.8.78 üzerinden yapılır.

## Deneme kapsamı

- Her Ubuntu sürümünde ayrı diskler kullanılarak temiz kurulum, yerel v1.8.78 adayından yükseltme ve önceki yazılıma dönüş sınandı. Ubuntu 22.04’te yükseltme, çalışan 1.6.1 motoruyla başladı. v1.8.77’den doğrudan geçiş ve geri dönüş ayrıca güncelleme testinde denendi.
- Yeniden başlatmadan sonra panel HTTPS yanıtı, OpenConnect TLS/DTLS bağlantısı ve WireGuard trafiği doğrulandı. Yükseltme sırasında test oturumu açık kaldı. İki turda üçer eşzamanlı bağlantı kuruldu.
- Kurulum denemeleri geçici sertifikalar ve yerel paketlerle yapıldı. Ubuntu 24.04’te ilk denemede bir bağlantı çerezi reddedildi. Sonraki bağımsız denemelerde tekrarlanmadı.

GitHub yayını, 22.04 ve 24.04 amd64 için ayrı motor paketleri içerir. Ubuntu 26.04’te ana panel dağıtımın ocserv paketini kullanır. Özel 26.04 motoru yalnızca laboratuvarda doğrulandı. ARM64, harici sertifika alımı ve fiziksel iPhone video performansı bu denemelerin kapsamı dışındadır.
