# Ubuntu 22.04, 24.04 ve 26.04 için çevrimdışı taşıma deneyi

Her dağıtımda iki bağımsız, kullanılıp atılabilir amd64 QEMU konuğu gerekir. `pair.sh` aynı temiz işletim sistemi kalıbından iki ayrı disk oluşturur ve her açılışın başarılı olmasını bekler. Konuklar yalnızca sanal diskle veri paylaşır. İnternet, fiziksel ağ, üretim alan adı, canlı sunucu, müşteri verisi, Telegram hesabı ve gerçek VPS yedeği kullanmayın. Hata deneyi hedefin hizmetlerini kasıtlı olarak durdurur.

## Hazırlık

Linux ana makinesinde root olmadan çalışın. QEMU x86_64, qemu-img, GNU tar ve tar girdisini destekleyen mke2fs gerekir. `pack.sh` için temiz v1.8.79 ve v1.8.80 kaynak dizinlerini ve Jammy çevrimdışı ocserv 1.6.1 amd64 arşivini hazırlayın. Betik arşivin SHA-256 değerini doğrular. Bu dizinde motor, işletim sistemi, çekirdek ve paket arşivleri dağıtılmaz.

Her işletim sistemi için bağımsız ve bölümsüz ext4 `base.raw`, o sürümün `kernel.bin` dosyası ve virtio-blk destekli `init.cpio` hazırlayın. Ubuntu Base, dağıtımın kendi generic çekirdeği ve ona ait modüller kullanıldı. TUN, dummy, WireGuard, ağ ad alanı, netfilter, NAT ve sch_fq_codel çalışmalı. Örnek düzen 2800 MiB kök disk, 1300 MiB RAM ve iki sanal işlemci kullanır.

- Temiz konukta systemd-sysv, dbus, iproute2, iptables, wireguard-tools, openconnect, kmod, openssl, iputils-ping, ca-certificates, procps, python3, python3-venv, python3-pip, python3-cryptography, sudo, curl ve certbot kurulu olmalı. Panel veya ocserv önceden kurulu olmamalı.
- İmzaları veya özetleri doğrulanmış dağıtım paketlerini, ocserv ve yükleyicinin tüm bağımlılıklarını yerel APT deposuna ekleyin. Her iki sürümün requirements.txt dosyasına uyan wheel paketlerini `/lab/wheels` dizinine koyun. `/etc/pip.conf` içinde `[global]` altında `no-index = true` ve `find-links = /lab/wheels` kullanın.
- `/etc/hosts` içinde localhost, LAB, vpn.example.test ve sub.example.test adlarını 127.0.0.1 adresine bağlayın. Yalnız bu test kalıbında `/lab/ready` dosyasına tarih yazın ve `/lab/data` dizinini oluşturun.
- initramfs `/dev/vda` üzerindeki ext4 kökü bağlamalı ve systemd başlatmalıdır. systemd öncesinde veya servisin ön koşulu olarak `/dev/vdb` ext4 diskini salt okunur biçimde `/lab/data` altına bağlayın. `lo` ve `labuplink` adlı bir dummy arabirimini açın. Dummy adresi 192.0.2.1/24, varsayılan ağ geçidi 192.0.2.2 olsun. QEMU ağ kartı oluşturmaz.
- Aşağıdaki birimi kalıpta etkinleştirin. Konuk normal olarak kapanır. Açılışlar arasında kök diski sıfırlamayın.

```ini
[Unit]
Description=Offline panel test
After=network.target ocserv.service ocserv-panel.service
ConditionVirtualization=vm
ConditionKernelCommandLine=userrtm.lab=1
ConditionPathExists=/lab/data/run.sh

[Service]
Type=oneshot
ExecStart=/bin/bash /lab/data/run.sh
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=1200

[Install]
WantedBy=multi-user.target
```

## Çalıştırma

Aşağıdaki komutlar `tests/ubuntu80` içinden, belirtilen kaynaklar ve kalıplar hazır olduğunda çalışır. Mevcut çıktı dizinleri ve mevcut veri diski üzerine yazılmaz.

```bash
bash pack.sh /lab/v1.8.79 /lab/v1.8.80 /lab/jammy-engine.tar.gz data.raw
for ubuntu in 22.04 24.04 26.04; do
    image="/lab/$ubuntu"
    bash pair.sh "$image/base.raw" "$image/kernel.bin" "$image/init.cpio" data.raw "test-$ubuntu" || exit 1
done
```

Yükleyici yalnızca GitHub etiketinin indirilmesi aşamasında yerel arşiv kullanır. Test sertifikaları yerelde üretilir. Paket kurulumu, sürüm denetimi, güncelleyici, systemd servisleri, OpenConnect ve WireGuard konukta çalışır.

| Açılış | Beklenen sonuç |
| --- | --- |
| old | Kaynakta 1.8.79 kurulur. Deneme hesabıyla TLS ve DTLS oturumu kurulur, WireGuard üzerinden ping geçer. |
| clean | Ayrı hedefte 1.8.80 sıfırdan kurulur ve HTTPS üzerinden kontrol edilir. |
| source | Kaynak aktif DTLS oturumu varken 1.8.80'e yükseltilir. ocserv işlem kimliği, bağlantı, yedek, ayarlar ve hesap özetleri kontrol edilir. Saklama ilkesi ve iki sahte Telegram hedefinin yerel geçmişi sınanır. Üç yapay hesap, bir kayıtlı düğüm ve bir geçit şifreli arşive yazılır. Dolu kaynağa geri yükleme engellenmelidir. |
| destination | Yanlış parola, değişmiş arşiv ve geçersiz onay reddedilir. HTTPS denetiminde kasıtlı hata oluşturulur. Önce dosyalar ve servisler geri dönmeli, ardından normal taşıma başarıyla tamamlanmalıdır. Hedef kendi sertifikasını ve API erişim belirtecini korur. Kaynak kapandıktan sonra test hub'ı elle etkinleştirilir. |
| reboot | Taşınan hesapla yeniden TLS ve DTLS oturumu kurulur. HTTPS, UDP, kullanıcı verileri ve WireGuard ping sınanır. |

Beş günlükte de ilgili `LAB_PASS` satırı görülmeli, hiçbirinde `LAB_FAIL` olmamalıdır. Bu deney gerçek Telegram teslimatını, DNS değişikliğini, dış ağ performansını veya canlı uzak düğüm güncellemesini ölçmez. Ham günlükleri veya sanal diskleri yayımlamayın. Geçici `move.raw` içinde yapay test anahtarı ve arşiv birlikte tutulur. Deney bitince özel çıktı dizinini silin. Gerçek taşımada parolayı her zaman arşivden ayrı saklayın.
