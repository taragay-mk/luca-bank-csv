# luca-bank-csv

Türkiye bankalarına ait hesap ekstrelerini (başlangıçta **VakıfBank Excel/CSV**; ileride diğer bankalar ve `pdfplumber` ile PDF desteği için genişletilebilir mimari) **Luca MMP** otomatik banka aktarımı ile tam uyumlu, hatasız **4 sütunlu CSV** dosyalarına dönüştüren Python CLI aracı.

## Özellikler

- **Luca MMP uyumlu çıktı standardı**
  - Kodlama: ANSI (`cp1254` / Windows-1254)
  - Satır sonu: `\r\n`, ayırıcı: `;`
  - Başlık: `Tarih;Tutar;Evrak No;Açıklama`
  - Tarih formatı: `GG.AA.YYYY`
  - Tutar formatı: Türkçe sayı biçimi (`1.250,50`, `-850,00`; çıkışlar negatif)
  - Evrak No: Bilimsel gösterim veya `.0` eki olmadan düz metin
  - Açıklama: Maksimum **99 karakter**
  - Otomatik dosya adlandırma ve sıra artırma: `YYYYAAGG_{IBAN}_{SEQ:03d}.csv` (`001` → `002` → `003`)
- **SQL güvenliği ve metin temizleme**
  - Luca `Banka SQL Exception (Update)` hatasını önlemek için `'`, `"`, `\`, `;`, `%` karakterleri tamamen temizlenir.
  - `\r`, `\n` ve bölünemez boşluk (`\xa0`) tek boşluğa indirgenir.
  - Standart kısaltmalar uygulanır (`ANONİM ŞİRKETİ` → `A.Ş.`, `LİMİTED ŞİRKETİ` → `LTD. ŞTİ.`, `YETKİLENDİRİLMİŞ` → `YETK.`).
  - Şube adları, `.VN:`, `.VD:`, sorgu numaraları ve açıklama içindeki tekrarlanan IBAN kalıpları temizlenir.
- **Zorunlu döviz kuru koruma**
  - Açıklama içinde `Döviz Satış Kur: 49,8219` veya `Döviz Alış Kur: 45,1234` gibi kur bilgisi varsa kısaltma öncesi ayrılır. 99 karakter sınırı aşılırsa **kur asla kesilmez**; ön ek kısaltılır.
- **Kural motoru ve yerel özelleştirme**
  - Çalışma dizininde `rules.local.yaml` varsa özel kurallar yerleşik kurallardan önce uygulanır.
- **Hibrit inceleme modu (`--review`)**
  - Her satır eşleşen kural etiketiyle (`POS_BATCH`, `HAVALE`, `FAST`, `VIRMAN`, `UNMATCHED` vb.) işaretlenir.
  - `--review` parametresi verildiğinde yalnızca `UNMATCHED` satırları içeren `*_review.csv` dosyası üretilir.

## Kurulum

```bash
git clone https://github.com/taragay-mk/luca-bank-csv.git
cd luca-bank-csv
```

### Linux (Bash / Fish) — `uv` ile (önerilen)

```bash
uv venv
uv pip install -e ".[dev]"

# Bash
source .venv/bin/activate

# Fish
source .venv/bin/activate.fish
```

### Windows 11 (PowerShell) — `uv` ile (önerilen)

```powershell
uv venv
uv pip install -e ".[dev]"
.\.venv\Scripts\Activate.ps1
```

### Alternatif: `uv sync` ile kurulum

Sanal ortamı elle etkinleştirmek istemezseniz:

```bash
uv sync --extra dev
uv run luca-csv input/vakifbank_ekstre.xlsx
```

### Alternatif: `pip` ile kurulum

```bash
python -m venv .venv
source .venv/bin/activate          # Linux (Bash)
source .venv/bin/activate.fish     # Linux (Fish)
.\.venv\Scripts\Activate.ps1       # Windows 11 (PowerShell)
pip install -e ".[dev]"
```

İleride PDF desteği için opsiyonel bağımlılık:

```bash
uv pip install -e ".[pdf]"
```

## Hızlı Başlangıç

### Linux (Bash / Fish)

```bash
# Temel kullanım (çıktı varsayılan olarak ./output dizinine yazılır)
luca-csv input/vakifbank_ekstre.xlsx

# Hedef dizin belirterek
luca-csv input/vakifbank_ekstre.xlsx -o output/2026-12

# Eşleşmeyen (UNMATCHED) satırları inceleme dosyasına ayırarak
luca-csv input/vakifbank_ekstre.xlsx -o output/ --review
```

### Windows 11 (PowerShell)

```powershell
# Temel kullanım
luca-csv .\input\vakifbank_ekstre.xlsx

# Hedef dizin belirterek
luca-csv .\input\vakifbank_ekstre.xlsx -o .\output\2026-12

# Eşleşmeyen (UNMATCHED) satırları inceleme dosyasına ayırarak
luca-csv .\input\vakifbank_ekstre.xlsx -o .\output\ --review
```

Örnek terminal özeti:

```text
Banka     : VakıfBank
IBAN      : TR000001500000000000000001
Çıktı     : output/20261215_TR000001500000000000000001_001.csv
Toplam    : 12 satır
Giriş     : 45.250,00
Çıkış     : -18.750,50
Net       : 26.499,50
Eşleşmeyen: 1 satır
Kurallar  : POS_BATCH=3, HAVALE=2, FAST=2, VIRMAN=2, MAAS=1, SWIFT=1, UNMATCHED=1
İnceleme  : output/20261215_TR000001500000000000000001_001_review.csv
```

## Yerel Kural Tanımlama (`rules.local.yaml`)

Müşteriye veya firmaya özel açıklamaları git deposuna eklemeden özelleştirmek için:

```bash
cp rules.local.example.yaml rules.local.yaml
```

`rules.local.yaml` dosyası `.gitignore` içinde tanımlıdır. Dosyada tanımlı `overrides` kuralları yerleşik kurallardan önce çalışır.

## Desteklenen VakıfBank İşlemleri

- `Batch Yatan` (`POS_BATCH`)
- `Batch Komisyonu` (`POS_KOMISYON`)
- `POS Yazılım Donanım Bakım Ücreti Fiziki POS` (`POS_BAKIM`)
- `Alınan havale` / EFT / Cari çıkış (`HAVALE`, `EFT`, `CARI`)
- `Gelen FAST Anlık Ödeme` (`FAST`)
- `Virman` / `Para İsteme Virman` (`VIRMAN` — döviz kuru korunarak)
- Maaş ödemesi (`MAAS`)
- İade / emanet ödemesi (`IADE_EMANET`)
- Swift / ihracat bedeli (`SWIFT`)

## Proje Yapısı

```text
src/luca_bank_csv/
├── cli.py                # luca-csv komut satırı arayüzü
├── reporter.py           # Özet raporlama ve satır işleme
├── core/
│   ├── cleaner.py        # SQL güvenliği, kısaltmalar, FX kur koruma
│   ├── formatter.py      # cp1254 CSV yazıcı, Türkçe tutar, sıra numaralama
│   └── rules.py          # rules.local.yaml + yerleşik açıklama kuralları
└── parsers/
    ├── base.py           # BankParser arayüzü ve veri modelleri
    ├── detector.py       # Banka ve dosya biçimi algılayıcı
    └── vakifbank.py      # VakıfBank Excel/CSV ayrıştırıcısı
```

## Testler

```bash
pytest
```

## Güvenlik ve Gizlilik Notu

`.gitignore` dosyası `*.xlsx`, `*.xls`, `*.pdf`, `*.csv`, `input/`, `output/` ve `rules.local.yaml` dosyalarını otomatik olarak hariç tutar. Gerçek müşteri verisi, IBAN veya VKN içeren dosyaları kesinlikle depoya eklemeyin.

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında lisanslanmıştır.
