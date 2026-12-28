# v1.8.81 · Müşteri araçları ve sunucu kapasitesi

Birden çok hesabı birlikte yönetebilir, her hesabın sonucunu inceleyebilir ve sunucuların durumunu tek ekranda karşılaştırabilirsiniz.

## Müşteri işlemleri

**Müşteriler → Müşteri araçları** bölümünde en fazla 100 hesap seçebilirsiniz. Bir işlemde süre uzatabilir, duraklatabilir, yeniden açabilir, cihaz sınırını değiştirebilir veya gruba atayabilirsiniz. Müşteri grubu ile bayi grubu ayrı alanlardır. Gruplar, VPN erişim kurallarını veya yönetici yetkilerini değiştirmez. Ana listede kullanıcı adına, nota, gruba ve bayiye göre arama yapabilirsiniz.

1. Hesapları seçip işlemi belirleyin. Önizleme hangi hesapların değişeceğini ve hangilerinin atlanacağını gösterir.
2. Onaydan önce eski ve yeni değerleri karşılaştırın. Önizleme beş dakika geçerlidir. Kimlik veya kayıt değişirse yeniden önizleme gerekir.
3. Sonucu **Geçmiş** sekmesinde kontrol edin. Son 20 toplu işlem saklanır. Geri alma yalnızca kimliği ve ilgili bilgileri hâlâ eşleşen hesaplarda uygulanır. Eski oturumları yeniden oluşturmaz.

Duraklatma, seçilen hesapların erişimini kapatır ve açık oturumları sonlandırmayı dener. Süresi biten hesapta önce süreyi uzatın. Sınırsız hesaplar süre uzatmada atlanır. Cihaz sınırı 1–10 arasındadır. Daha düşük sınır etkin oturumları düşürecekse ya da oturum sayısı doğrulanamazsa hesap atlanır.

**Çöp kutusu** son 100 panel silme işleminin hesap ayarlarını tutar. Eski parola, bağlantılar, cihaz geçmişi ve trafik kayıtları geri yüklenmez. Yeni parola ile geri getirilen hesap duraklatılmıştır. İzinleri kontrol edip hesabı yeniden açın. Aynı kullanıcı adı yeniden kullanıldığında eski kayıt yeni hesaba bağlanmaz. Dış API ile kalıcı silme davranışı korunur.

**Ücret** sekmesi aynı dönem uzunluğuna sahip paketlerde kalan değeri, fiyat farkını, ek ödemeyi ve iadeyi TMT olarak hesaplar. Gün ve ücret bilgilerini elle girin. Örneğin 30 günlük dönemde 20 gün kalmışsa 150 TMT’den 250 TMT’ye geçiş farkı 66,67 TMT’dir. Hesaplama ödeme almaz ve aboneliği değiştirmez.

## Sunucular

**VPN sunucuları → Güncellemeler ve kapasite** ekranında ana sunucu ile Node ajanlarını karşılaştırın. Güncelleme gerekenleri filtreleyebilir ve uygun ajanları seçip onaylayabilirsiniz. Bu ekran kendiliğinden güncelleme göndermez.

Boş oturum tahmini, yapılandırılmış sınırdan son altı dakikadaki en yüksek ölçümü çıkarır. En az iki dakikaya yayılan üç ölçüm gerekir. Kaynak değişirse, ölçümler eskirse veya sınır güvenilir değilse tahmin gizlenir. Ana sunucu sağlık geçmişini, Node ise kendi oturum örneklerini kullanır. Eski Node ajanı sınırı bildirmeyebilir. Bu hesap donanımın kaldırabileceği müşteri sayısını, bant genişliğini veya oyun performansını öngörmez.

## Güncelleme

**Ayarlar → Güncelleme ve geri alma** bölümünde sürümü kontrol edin. v1.8.81 göründüğünde güncellemeyi yükleyin. Panel yeniden başlarken yönetim ekranı kısa süre erişilemez olabilir. Müşteri hesapları kendiliğinden değiştirilmez. Node ajanları ayrı güncellenir.
