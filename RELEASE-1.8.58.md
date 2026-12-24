# UserrTM AnyConnect Panel v1.8.58

## Tünel hız geçmişi

**Ayarlar → VPN sağlık takibi → Müşterilerde toplu yavaşlama → Tünel geçmişi ve hassasiyet** bölümünü aç ve tüneli seç.

- Grafik son 24 saati birer saatlik dilimlerle gösterir. Bir sütuna dokunarak o saatin medyan indirme hızını, ölçüm sayısını, yeterli sayıda hesabın karşılaştırıldığı ölçümleri ve şüpheli ölçümleri görebilirsin. Saatler cihazının yerel saatine göredir.
- Turuncu sütun, o saat içinde en az bir şüpheli ölçüm olduğunu gösterir. Ölçüm bulunmayan saatler boş kalır.
- Şüpheli ölçümler listesinde saat, önceki ve güncel medyan hız, veri aktaran, karşılaştırılan ve yavaşlayan hesap sayıları ile o sırada kullanılan hassasiyet yer alır. Sayfalarda en fazla 30 kayıt gösterilir.
- Gözlem sırasında da kayıt tutulur. Gözlem bitince yalnız yeni ölçümler bildirim oluşturabilir. v1.8.57'den gelen sayaçlar ve gözlemin bitiş saati korunur. Ayrıntılı geçmiş v1.8.58 kurulduktan sonra başlar.

## Tünel başına hassasiyet

Standart ayarda en az üç uygun hesap gerekir. Az kullanılan bir tünelde hassas modu seçebilirsin. Yalnız iki uygun hesap varken ikisinin de yavaşlaması gerekir. Tek hesap alarm oluşturmaz. Az sayıda hesapla yanlış uyarı riski artabilir.

Hesabın önceki referansı en az 1 Mbps olmalıdır. Hızı hem 0,60 Mbps altında hem de referansının en fazla yarısındaysa hesap yavaş sayılır. Karşılaştırılanların en az üçte ikisi art arda üç ölçümde yavaşladığında uyarı, iki sağlıklı ölçümde düzelme bildirimi oluşur. Hassasiyeti değiştirdiğinde yalnız seçilen tünelin tamamlanmamış ölçümü ve onay bekleyen sayacı sıfırlanır.

## Telegram ve DNS

- Toplu yavaşlama uyarısında karşılaştırılan ve yavaşlayan hesap sayıları ile önceki ve yeni medyan hız görünür. Ayrı tünel trafiği uyarısı, toplam trafik hızındaki değişimi ve açık oturum sayısını gösterir.
- Panel, DNS kontrolü başarısız olduğunda alan adının bulunamaması, geçici hata, diğer çözümleyici hataları, boş yanıt, beklenmeyen IPv6 adresi, birden fazla IPv4 adresi veya kayıtlı IPv4 ile uyuşmazlık durumlarını ayırır. Eski kayıtlar için ayrıntı uydurulmaz.
- Tünel geçmişi yalnız toplu ölçümleri içerir. Müşteri adı, IP adresi, oturum kimliği, ham DNS yanıtı veya trafik içeriği eklenmez. Takip kapatıldığında yeni kayıt alınmaz. Geçmiş 24 saatin sonunda silinir. Tünel değişirse eski bağlantının ölçümleri ve hassasiyeti yeni bağlantıya taşınmaz.

Hızlar VPN üzerinden gerçekleşen veri aktarımını gösterir. Bir ölçüm telefondaki hat kapasitesini, paket kaybını veya yavaşlamanın nedenini tek başına belirleyemez. Bu sürüm VPN bağlantı sınırlarını, tünel erişimini ve otomatik kurtarma tercihlerini değiştirmez.
