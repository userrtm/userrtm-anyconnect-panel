# v1.8.95 · Yüksek müşteri sayısında yedekleme ve yarım kalan güncellemeler

## K3 · Yedekleme ve geri yükleme

- Panel, müşteri başına bağlantı sınırı dosyalarını ayrı sayar. Yedek başına en fazla 100.000 geçerli müşteri ayar dosyası ve dosya listesi dışında 4.999 diğer dosya kabul edilir. Eski, geçerli yedekler okunmaya devam eder.
- Boyut sınırları korunur. ZIP en fazla 48 MiB, tek dosya 64 MiB, açılmış veriler toplam 160 MiB olabilir. Büyük trafik kayıtları veya müşteri verileri bu sınırlara daha az hesapla da ulaşabilir. Eski dosya sayısı sınırını aşan bir yedeği geri yüklemek için hedef paneli önce v1.8.95 veya üstüne yükseltin.
- Panel, mevcut verilerden emniyet yedeği alınıp alınamayacağını servisleri durdurmadan önce denetler. Kapasite aşılırsa işlemi iptal eder ve nedenini gösterir. Geri yükleme başladığında verileri kilit altında yeniden denetler. Geri yüklemenin kendisi bağlantıları kesebilir.

## K4 · Yarım kalan yazılım güncellemesi

- Güncelleyici, değişikliklerden önce doğrulanmış bir yazılım yedeği ve geçici bir kurtarma kaydı hazırlar. Sürüm numarasını en son yazar, dosyaları yeniden okur ve kurulum kontrolleri başarıyla tamamlandığında kaydı kaldırır.
- İşlem yarıda kesilirse sonraki açılışta veya güncelleyici yeniden çalıştırıldığında önceki yazılım dosyaları geri alınır. Aynı sürüm onarımında ve kurtarma sırasında kesinti olursa doğrulanmış hedef dosyalar tamamlanır. Kurtarma kaydı ya da yedek doğrulanamazsa işlem durur ve yönetici kontrolü gerekir.
- Panel kesilen güncellemeyi bildirir. GitHub sürümü doğrulanırsa yönetici aynı sürümü yeniden deneyebilir. Güncelleyici, sürüm numarası eşleşse bile yönetilen dosyaları karşılaştırır.

## İlk geçiş

Eski panelin güncelleme düğmesi o paneldeki güncelleyiciyi çalıştırır. İlk geçişte de kesinti korumasından yararlanmak için mevcut panelde v1.8.95 etiketli kurucunun `--panel` seçeneğini kullanın. Yeni sürüm kurulunca sonraki panel güncellemeleri de bu korumayı kullanır.
