# Tünel seçimi ve profil kurulumu

Kişisel abonelik sayfasından VPN uygulamanızı açın. Birden fazla tünele erişiminiz varsa istediğiniz adresin yanındaki **Seç** seçeneğine dokunun. Seçtiğiniz adres profilin ilk sırasında yer alır. Panel dosyayı hazırlarken her tünel için güncel hesap izinlerini yeniden kontrol eder.

- **Cisco Secure Client (AnyConnect)** ile tek adrese bağlanabilir veya **Tüm tünelleri içe aktar** ile izinli adresleri birlikte ekleyebilirsiniz. Profil, seçtiğiniz adresi mobil uygulamada etkinleştirmek için `ActivateOnImport` kullanır. İçe aktarma mevcut profili değiştirebilir ve açık VPN bağlantısını kesebilir.
- **Android için OpenConnect** ile adresleri ayrı ayrı ekleyebilirsiniz. Toplu eklemek için **Tüm tünelleri indir** seçeneğine dokunun. XML dosyasını içe aktarmayı destekleyen OpenConnect 2.1.7 veya üzeri bir sürümle açıp istediğiniz adresleri onaylayın. Uygulama eski adresi gösteriyorsa **Connect → Selected server** bölümünden yeni adresi seçin.
- **iPhone’da VPN FIPS Mode** için Cisco kurulum ekranına yardım eklendi. Kişisel abonelik bağlantısı bu ayarı otomatik olarak değiştiremez. Ayar tüm bağlantıları etkiler. Kurum politikanız izin veriyorsa Cisco içinde **Settings → VPN FIPS Mode** seçeneğini kapatabilirsiniz. Yönetilen cihazlarda bu ayarı yönetici, MDM üzerinden `EnableFipsMode` ile denetleyebilir.

Kişisel bağlantılarınızı paylaşmayın. Güncelleme mevcut müşteri ve tünel atamalarını veya VPN sunucusu ayarlarını değiştirmez.

## Uygulama kılavuzları

- [Cisco mobil profil ayarları](https://www.cisco.com/c/en/us/td/docs/security/vpn_client/anyconnect/Cisco-Secure-Client-5/admin/guide/b-cisco-secure-client-admin-guide-5-1/anyconnect-profile-editor.html)
- [Cisco iOS yönetim ayarları](https://www.cisco.com/c/en/us/td/docs/security/vpn_client/anyconnect/Cisco-Secure-Client-5/admin/guide/b-cisco-secure-client-admin-guide-5-1/b_AnyConnect_Administrator_Guide_4-4_chapter_01101.html)
- [OpenConnect sürüm notları](https://getopenconnect.app/changelog.html) ve [kurulum kılavuzu](https://getopenconnect.app/guide.html)
